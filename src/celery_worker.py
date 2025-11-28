import os
import json
import asyncio
from celery import Celery
from dotenv import load_dotenv
from supabase import create_client, Client
from src.services.video_renderer import VideoRenderer

# Load environment variables
load_dotenv()

# Get configuration from environment
CELERY_BROKER_URL = os.getenv(
    "CELERY_BROKER_URL", "amqp://customuser:custompassword@rabbitmq:5672//")
CELERY_BACKEND_URL = os.getenv("CELERY_BACKEND_URL", "redis://redis:6379/0")

# Initialize Supabase client (uses service role key to bypass RLS)
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")

supabase_client: Client | None = None
if SUPABASE_URL and SUPABASE_SERVICE_KEY:
    try:
        supabase_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
        print("✓ Supabase client initialized successfully")
    except Exception as e:
        print(f"✗ Failed to initialize Supabase client: {str(e)}")
else:
    print("⚠ Supabase credentials not found. Database updates will be skipped.")

# Initialize Celery application
celery_app = Celery(
    "caption_ninja",
    broker=CELERY_BROKER_URL,
    backend=CELERY_BACKEND_URL,
)

# Configure Celery
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,  # 30 minutes
    task_soft_time_limit=25 * 60,  # 25 minutes
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,
)


def update_job_on_completion(job_id: str, transcription_data: dict, status: str = "transcribed", organization_id: str = None) -> None:
    """
    Update job record in Supabase when transcription completes.

    Args:
        job_id: The job ID
        transcription_data: The transcription result data
        status: The job status ('transcribed' or 'failed')
        organization_id: Optional organization ID for organizing storage files
    """
    if not supabase_client:
        print(
            f"⚠ Skipping database update for job {job_id}: Supabase client not initialized")
        return

    try:
        caption_json_data = None

        # If successful transcription, upload JSON to Supabase Storage
        if status == "transcribed" and transcription_data.get("segments"):
            json_filename = f"{job_id}_transcription.json"
            json_content = json.dumps(transcription_data, indent=2)

            # Use organization_id folder structure if provided, otherwise use root
            json_storage_path = f"{organization_id}/{json_filename}" if organization_id else json_filename

            # Upload to transcriptions bucket
            # Convert JSON string to raw bytes (Supabase Python client expects bytes, not BytesIO)
            json_bytes = json_content.encode('utf-8')

            # Upload with application/json content type (now supported in transcriptions bucket)
            upload_response = supabase_client.storage.from_("transcriptions").upload(
                path=json_storage_path,
                file=json_bytes,
                file_options={"content-type": "application/json"}
            )

            # Convert upload response to dict if needed
            # The upload response usually contains 'path', 'id', 'fullPath', etc.
            if hasattr(upload_response, 'json'):
                caption_json_data = upload_response.json()
            elif hasattr(upload_response, 'dict'):
                caption_json_data = upload_response.dict()
            elif isinstance(upload_response, dict):
                caption_json_data = upload_response
            else:
                # Fallback: create a dict with the path
                caption_json_data = {"path": json_storage_path}

            print(
                f"✓ Uploaded transcription JSON for job {job_id} to {json_storage_path}")
            print(f"  Upload response: {caption_json_data}")

        # Update job record in database
        update_data = {"status": status}
        if caption_json_data:
            update_data["caption_json"] = caption_json_data

        result = supabase_client.table("jobs").update(
            update_data).eq("id", job_id).execute()

        if result.data:
            print(f"✓ Updated job {job_id} in database: status={status}")
        else:
            print(f"⚠ No job found with ID {job_id}")

    except Exception as e:
        print(f"✗ Failed to update job {job_id} in Supabase: {str(e)}")


# Auto-discover tasks from the application
# celery_app.autodiscover_tasks(['src.tasks'])


@celery_app.task(name="test_task")
def test_task(message: str) -> dict:
    """
    Test task to verify Celery worker is functioning.

    Args:
        message: A test message string

    Returns:
        dict: A dictionary containing the processed message
    """
    return {"status": "success", "message": f"Processed: {message}"}


# Example transcription task with WhisperX
@celery_app.task(name="transcribe_video", bind=True, soft_time_limit=7200, time_limit=7500)
def transcribe_video(self, storage_path: str, job_id: str, language: str = None) -> dict:
    """
    Transcribe video using WhisperX with alignment and optional diarization.

    Args:
        storage_path: Path to the video file in Supabase Storage (e.g. "org_id/job_id.mp4")
        job_id: Job identifier for tracking
        language: Optional language code (e.g., 'en', 'es', 'fr')

    Returns:
        dict: Transcription results with job_id, status, language, and segments
    """
    import whisperx
    import torch
    import gc

    try:
        # Step 1: Download video from Supabase Storage to memory
        self.update_state(state='PROGRESS', meta={
                          'step': 'Downloading video', 'progress': 5})
        print(f"Downloading video from path: {storage_path}")

        if not supabase_client:
            raise Exception(
                "Supabase client not initialized, cannot download video.")

        # Extract organization_id from storage_path for later use
        # storage_path format: organization_id/job_id.ext
        organization_id = None
        if '/' in storage_path:
            organization_id = storage_path.split('/')[0]
            print(f"DEBUG: Extracted organization_id: {organization_id}")

        # Download from Supabase Storage
        # Ensure storage_path is a clean path (no leading/trailing slashes, no URL format)
        clean_path = storage_path.strip().lstrip('/').rstrip('/')
        print(f"DEBUG: Downloading from bucket 'videos' path '{clean_path}'")
        print(f"DEBUG: Original storage_path was: '{storage_path}'")

        try:
            # Download using the clean path
            # The Supabase Python client download method expects just the path, not a URL
            video_data = supabase_client.storage.from_(
                "videos").download(clean_path)
            print(
                f"DEBUG: Download successful, received {len(video_data)} bytes")

            # Check if we got a small file (likely an error message)
            if len(video_data) < 1000:
                preview = video_data[:200].decode('utf-8', errors='ignore')
                print(
                    f"WARNING: Downloaded file is very small! Content preview: {preview}")
                raise ValueError(
                    f"Downloaded file is too small ({len(video_data)} bytes). Possible error response: {preview}")

        except Exception as e:
            error_msg = str(e)
            print(f"ERROR: Supabase download failed: {error_msg}")
            print(f"ERROR: Attempted path: '{clean_path}'")
            print(f"ERROR: Exception type: {type(e).__name__}")
            # If the error mentions URL extraction, provide a clearer error message
            if "extract" in error_msg.lower() or "url" in error_msg.lower():
                raise ValueError(
                    f"Failed to download video from storage. The Supabase client may be expecting a different path format. "
                    f"Path provided: '{clean_path}' (format: organization_id/filename.mp4). "
                    f"Please verify the file exists in storage and the path is correct. "
                    f"Original error: {error_msg}"
                )
            raise

        # Step 2: Load audio from memory using ffmpeg
        self.update_state(state='PROGRESS', meta={
                          'step': 'Loading audio', 'progress': 10})
        print("Loading audio from memory...")

        import subprocess
        import numpy as np

        # Use ffmpeg to decode audio from memory to raw PCM
        # Input: pipe:0 (stdin) -> Output: pipe:1 (stdout) as s16le PCM
        try:
            process = subprocess.Popen(
                [
                    'ffmpeg',
                    '-i', 'pipe:0',           # Read from stdin
                    '-f', 's16le',            # Output format: signed 16-bit little endian
                    '-ac', '1',               # Channels: 1 (mono)
                    # Sample rate: 16kHz (required by Whisper)
                    '-ar', '16000',
                    '-acodec', 'pcm_s16le',   # Audio codec
                    'pipe:1'                  # Write to stdout
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE    # Capture stderr to debug if needed
            )

            # Write video data to stdin and get audio data from stdout
            out, err = process.communicate(input=video_data)

            if process.returncode != 0:
                raise RuntimeError(f"FFmpeg failed: {err.decode('utf-8')}")

            # Convert raw bytes to numpy array (float32 normalized to [-1, 1])
            # Whisper expects float32 audio
            audio = np.frombuffer(out, np.int16).flatten().astype(
                np.float32) / 32768.0

            print(f"✓ Audio loaded successfully (Shape: {audio.shape})")

        except Exception as e:
            print(f"ERROR: Failed to decode audio with ffmpeg: {str(e)}")
            raise

        device = "cuda" if torch.cuda.is_available() else "cpu"
        compute_type = "float16" if torch.cuda.is_available() else "int8"
        WHISPER_MODEL = "large-v2"
        HF_TOKEN = os.getenv("HUGGINGFACE_TOKEN")

        # Step 3: Transcribe
        self.update_state(state='PROGRESS', meta={
                          'step': 'Loading transcription model', 'progress': 25})
        print("Loading transcription model...")

        model = whisperx.load_model(
            WHISPER_MODEL, device, compute_type=compute_type)

        self.update_state(state='PROGRESS', meta={
                          'step': 'Transcribing audio', 'progress': 30})
        print("Starting transcription...")

        result = model.transcribe(
            audio, language=language, batch_size=16 if device == "cuda" else 8)

        # Update progress after transcription completes
        self.update_state(state='PROGRESS', meta={
                          'step': 'Transcription complete', 'progress': 50})

        detected_language = result.get("language", language or "en")
        language_code = detected_language
        print(
            f"✓ Transcription complete (detected language: {language_code})")

        # Clean up model
        del model
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        # Step 4: Align timestamps
        self.update_state(state='PROGRESS', meta={
                          'step': 'Loading alignment model', 'progress': 55})
        print("Loading alignment model...")

        model_a, metadata = whisperx.load_align_model(
            language_code=language_code, device=device)

        self.update_state(state='PROGRESS', meta={
                          'step': 'Aligning timestamps', 'progress': 60})
        print("Aligning timestamps...")

        result = whisperx.align(
            result["segments"], model_a, metadata, audio, device)
        print("✓ Timestamps aligned")

        # Update progress after alignment completes
        self.update_state(state='PROGRESS', meta={
                          'step': 'Timestamps aligned', 'progress': 70})

        # Clean up alignment model
        del model_a
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        # Step 5: Speaker Diarization (Optional - only if HF token is available)
        if HF_TOKEN and len(result.get("segments", [])) > 0:
            self.update_state(state='PROGRESS', meta={
                              'step': 'Identifying speakers', 'progress': 75})
            print("Identifying speakers...")
            try:
                diarize_model = whisperx.DiarizationPipeline(
                    use_auth_token=HF_TOKEN,
                    device=device
                )
                diarize_segments = diarize_model(audio)
                result = whisperx.assign_word_speakers(
                    diarize_segments, result)
                print("✓ Speaker diarization complete")

                # Clean up diarization model
                del diarize_model
                if device == "cuda":
                    torch.cuda.empty_cache()
                gc.collect()
            except Exception as e:
                # If diarization fails, continue without it
                print(
                    f"Diarization failed (continuing without speaker labels): {str(e)}")

        # Step 6: Return final result
        self.update_state(state='PROGRESS', meta={
                          'step': 'Finalizing', 'progress': 95})

        result_data = {
            "job_id": job_id,
            "status": "COMPLETED",
            "language": language_code,
            "segments": result.get("segments", []),
            "message": "Transcription completed successfully"
        }

        # Update database with transcription result
        update_job_on_completion(
            job_id, result_data, status="transcribed", organization_id=organization_id)

        return result_data

    except Exception as e:
        # Clean up on error
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        error_message = f"Transcription failed: {str(e)}"
        print(f"ERROR: {error_message}")

        error_result = {
            "job_id": job_id,
            "status": "FAILED",
            "message": error_message
        }

        # Update database with failure status
        # Try to extract organization_id from storage_path if available
        org_id = None
        try:
            if 'storage_path' in locals() and '/' in storage_path:
                org_id = storage_path.split('/')[0]
        except Exception:
            pass
        update_job_on_completion(job_id, error_result,
                                 status="failed", organization_id=org_id)

        return error_result

    finally:
        # Cleanup is handled in the exception handler
        # No temporary files to clean up since we process in memory
        pass


@celery_app.task(name="export_video_with_captions", bind=True, soft_time_limit=3600, time_limit=3900)
def export_video_with_captions(self, job_id: str, caption_settings: dict = None) -> dict:
    """
    Export video with rendered captions using Playwright and FFmpeg.

    Args:
        job_id: Job identifier for tracking
        caption_settings: Optional caption styling settings (defaults to DB settings)

    Returns:
        dict: Export result with job_id, status, and output_video_url
    """
    try:
        if not supabase_client:
            raise Exception(
                "Supabase client not initialized, cannot export video.")

        # Step 1: Get job data from database
        self.update_state(state='PROGRESS', meta={
            'step': 'Loading job data', 'progress': 5})
        print(f"Loading job data for {job_id}")

        job_response = supabase_client.table("jobs").select(
            "*").eq("id", job_id).single().execute()

        if not job_response.data:
            raise ValueError(f"Job {job_id} not found")

        job_data = job_response.data
        organization_id = job_data.get("organization_id")

        if not organization_id:
            raise ValueError(f"Job {job_id} missing organization_id")

        # Step 2: Get video storage path
        input_video = job_data.get("input_video")
        if not input_video:
            raise ValueError(f"Job {job_id} missing input_video")

        # Extract path from input_video (could be dict with path/fullPath/full_path)
        if isinstance(input_video, dict):
            video_storage_path = input_video.get("path") or input_video.get(
                "fullPath") or input_video.get("full_path")
        elif isinstance(input_video, str):
            video_storage_path = input_video
        else:
            raise ValueError(f"Invalid input_video format for job {job_id}")

        if not video_storage_path:
            raise ValueError(f"Could not extract video path from input_video")

        # Ensure path doesn't have leading slash
        video_storage_path = video_storage_path.lstrip('/')

        # Step 3: Get transcription data
        self.update_state(state='PROGRESS', meta={
            'step': 'Loading transcription', 'progress': 10})
        print(f"Loading transcription for {job_id}")

        caption_json = job_data.get("caption_json")
        if not caption_json:
            raise ValueError(
                f"Job {job_id} missing transcription (caption_json)")

        # Extract transcription path
        if isinstance(caption_json, dict):
            transcript_path = caption_json.get("path") or caption_json.get(
                "fullPath") or caption_json.get("full_path")
        elif isinstance(caption_json, str):
            transcript_path = caption_json
        else:
            raise ValueError(f"Invalid caption_json format for job {job_id}")

        if not transcript_path:
            raise ValueError(
                f"Could not extract transcription path from caption_json")

        # Ensure path doesn't have leading slash
        transcript_path = transcript_path.lstrip('/')

        # Download transcription JSON
        transcript_data_bytes = supabase_client.storage.from_(
            "transcriptions").download(transcript_path)
        transcript_data = json.loads(transcript_data_bytes.decode('utf-8'))

        # Step 4: Get caption settings (use provided or from DB, or defaults)
        if caption_settings is None:
            caption_settings = job_data.get("caption_settings") or {}

        # Merge with defaults
        default_settings = {
            "bubbleColor": "rgba(244,176,0,.85)",
            "textColorActive": "#ffffff",
            "textColorIdle": "rgba(255,255,255,0.4)",
            "textShadow": True,
            "bounce": False,
            "bottomOffset": 50,
            "maxCharsPerGroup": 24,
            "maxLineSeconds": 6.0,
            "sentenceBreaks": True,
        }
        caption_settings = {**default_settings, **caption_settings}

        # Step 5: Update job status to rendering
        supabase_client.table("jobs").update({
            "status": "rendering"
        }).eq("id", job_id).execute()

        # Step 6: Initialize video renderer
        renderer = VideoRenderer(supabase_client)

        # Step 7: Progress callback
        def progress_callback(step: str, progress: int):
            self.update_state(state='PROGRESS', meta={
                'step': step, 'progress': progress})
            print(f"Export progress: {step} ({progress}%)")

        # Step 8: Render video
        output_filename = f"{job_id}_exported.mp4"
        output_storage_path = f"{organization_id}/{output_filename}"

        # Run async render_video
        # Create new event loop for this task (Celery tasks run in separate processes)
        # In forked workers, the event loop might be closed, so we need to check and create a new one
        loop = None
        try:
            loop = asyncio.get_event_loop()
            # Check if loop is closed (happens in forked Celery workers)
            if loop.is_closed():
                loop = None
        except RuntimeError:
            loop = None

        # Always create a new event loop if we don't have a valid one
        if loop is None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        try:
            output_path = loop.run_until_complete(
                renderer.render_video(
                    video_storage_path=video_storage_path,
                    transcript_data=transcript_data,
                    caption_settings=caption_settings,
                    output_storage_path=output_storage_path,
                    job_id=job_id,
                    progress_callback=progress_callback,
                )
            )
        finally:
            # Clean up the loop we created
            if not loop.is_running() and not loop.is_closed():
                try:
                    # Cancel all pending tasks
                    pending = asyncio.all_tasks(loop)
                    for task in pending:
                        task.cancel()
                    # Wait for tasks to complete cancellation
                    if pending:
                        loop.run_until_complete(asyncio.gather(
                            *pending, return_exceptions=True))
                    loop.close()
                except Exception as e:
                    print(f"Warning: Failed to properly close event loop: {e}")

        # Step 9: Update job with output video URL
        # Get signed URL or construct path
        output_video_url = output_path

        update_data = {
            "status": "completed",
            "output_video_url": output_video_url,
        }

        supabase_client.table("jobs").update(
            update_data).eq("id", job_id).execute()

        print(f"✓ Export completed for job {job_id}")

        return {
            "job_id": job_id,
            "status": "COMPLETED",
            "output_video_url": output_video_url,
            "message": "Video export completed successfully"
        }

    except Exception as e:
        error_message = f"Export failed: {str(e)}"
        print(f"ERROR: {error_message}")

        # Update job status to failed
        if supabase_client:
            try:
                supabase_client.table("jobs").update({
                    "status": "failed"
                }).eq("id", job_id).execute()
            except Exception as update_error:
                print(
                    f"ERROR: Failed to update job status: {str(update_error)}")

        return {
            "job_id": job_id,
            "status": "FAILED",
            "message": error_message
        }
