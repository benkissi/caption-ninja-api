import os
from celery import Celery
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get configuration from environment
CELERY_BROKER_URL = os.getenv(
    "CELERY_BROKER_URL", "amqp://customuser:custompassword@rabbitmq:5672//")
CELERY_BACKEND_URL = os.getenv("CELERY_BACKEND_URL", "redis://redis:6379/0")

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
def transcribe_video(self, video_path: str, job_id: str, language: str = None) -> dict:
    """
    Transcribe video using WhisperX with alignment and optional diarization.

    Args:
        video_path: Path to the video file
        job_id: Job identifier for tracking
        language: Optional language code (e.g., 'en', 'es', 'fr')

    Returns:
        dict: Transcription results with segments, timestamps, and optional speakers
    """
    import gc
    import torch
    import whisperx

    # Configuration
    # Auto-detect device: CUDA for NVIDIA GPUs, CPU otherwise
    # Note: Apple MPS is not officially supported by WhisperX
    DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
    COMPUTE_TYPE = "float16" if DEVICE == "cuda" else "int8"
    WHISPER_MODEL = "large-v2"
    HF_TOKEN = os.getenv("HUGGINGFACE_TOKEN")

    try:
        # Step 1: Load Audio
        self.update_state(state='PROGRESS', meta={
                          'step': 'Loading audio', 'progress': 10})
        audio = whisperx.load_audio(video_path)

        # Step 2: Transcription
        self.update_state(state='PROGRESS', meta={
                          'step': 'Transcribing', 'progress': 25})
        model = whisperx.load_model(
            WHISPER_MODEL, DEVICE, compute_type=COMPUTE_TYPE)
        result = model.transcribe(audio, batch_size=4, language=language)

        # Clean up transcription model
        del model
        if DEVICE == "cuda":
            torch.cuda.empty_cache()
        gc.collect()

        # Step 3: Alignment (Word-level timestamps)
        self.update_state(state='PROGRESS', meta={
                          'step': 'Aligning timestamps', 'progress': 50})
        language_code = result.get("language", language or "en")

        model_a, metadata = whisperx.load_align_model(
            language_code=language_code,
            device=DEVICE
        )
        result = whisperx.align(
            result["segments"], model_a, metadata, audio, DEVICE,
            return_char_alignments=False
        )

        # Clean up alignment model
        del model_a
        if DEVICE == "cuda":
            torch.cuda.empty_cache()
        gc.collect()

        # Step 4: Speaker Diarization (Optional - only if HF token is available)
        if HF_TOKEN and len(result.get("segments", [])) > 0:
            self.update_state(state='PROGRESS', meta={
                              'step': 'Identifying speakers', 'progress': 75})

            try:
                diarize_model = whisperx.DiarizationPipeline(
                    use_auth_token=HF_TOKEN,
                    device=DEVICE
                )
                diarize_segments = diarize_model(audio)
                result = whisperx.assign_word_speakers(
                    diarize_segments, result)

                # Clean up diarization model
                del diarize_model
                if DEVICE == "cuda":
                    torch.cuda.empty_cache()
                gc.collect()
            except Exception as e:
                # If diarization fails, continue without it
                print(
                    f"Diarization failed (continuing without speaker labels): {str(e)}")

        # Step 5: Return final result
        self.update_state(state='PROGRESS', meta={
                          'step': 'Finalizing', 'progress': 95})

        return {
            "job_id": job_id,
            "status": "COMPLETED",
            "language": language_code,
            "segments": result.get("segments", []),
            "message": "Transcription completed successfully"
        }

    except Exception as e:
        # Clean up on error
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        return {
            "job_id": job_id,
            "status": "FAILED",
            "message": f"Transcription failed: {str(e)}"
        }
