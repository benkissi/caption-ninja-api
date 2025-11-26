import os
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from celery.result import AsyncResult
from typing import Optional
from supabase import create_client, Client
import asyncio
import json
from sse_starlette.sse import EventSourceResponse

from src.schemas.transcription import (
    TranscriptionResponse,
    TranscriptionStatusResponse,
    TranscriptionResult,
)
from src.celery_worker import celery_app, transcribe_video

router = APIRouter(prefix="/transcribe", tags=["transcription"])

# Upload directory (shared volume with worker)
UPLOAD_DIR = Path("/app/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Initialize Supabase client for API operations
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")

supabase_client: Client | None = None
if SUPABASE_URL and SUPABASE_SERVICE_KEY:
    try:
        supabase_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
        print("✓ API Supabase client initialized successfully")
    except Exception as e:
        print(f"✗ Failed to initialize API Supabase client: {str(e)}")
else:
    print("⚠ Supabase credentials not found in API. Database operations will be skipped.")


@router.post("", response_model=TranscriptionResponse)
async def create_transcription(
    file: UploadFile = File(..., description="Video file to transcribe"),
    language: Optional[str] = Form(
        None, description="Language code (e.g., 'en', 'es', 'fr')"),
    user_id: Optional[str] = Form(None, description="User ID"),
    organization_id: Optional[str] = Form(None, description="Organization ID")
) -> TranscriptionResponse:
    """
    Upload a video file and start transcription task.

    Returns a job ID that can be used to check the transcription status.
    """
    # Validate file type
    allowed_extensions = {".mp4", ".mov",
                          ".avi", ".mkv", ".webm", ".flv", ".m4v"}
    file_ext = Path(file.filename).suffix.lower() if file.filename else ""

    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type. Allowed types: {', '.join(allowed_extensions)}"
        )

    # Generate unique job ID and file path
    job_id = str(uuid.uuid4())
    file_path = UPLOAD_DIR / f"{job_id}{file_ext}"

    try:
        # Save uploaded file temporarily
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)

        if not (supabase_client and user_id and organization_id):
            raise HTTPException(
                status_code=400,
                detail="Supabase client not available or missing user/organization ID"
            )

        # Upload video to Supabase Storage
        storage_path = f"{organization_id}/{job_id}{file_ext}"
        print(f"DEBUG: Uploading video to storage: {storage_path}")

        upload_response = None
        with open(file_path, "rb") as f:
            upload_response = supabase_client.storage.from_("videos").upload(
                storage_path,
                f,
                {"content-type": file.content_type or "video/mp4"}
            )

        # Convert response to dict if it's not already (Supabase client might return object or dict)
        # The upload response usually contains 'path', 'id', 'fullPath'
        input_video_data = upload_response.json() if hasattr(
            upload_response, 'json') else upload_response
        if hasattr(input_video_data, 'dict'):
            input_video_data = input_video_data.dict()

        print(f"✓ Uploaded video to storage. Response: {input_video_data}")

        # Delete local temp file - we only need it in storage
        if file_path.exists():
            file_path.unlink()
            print(f"✓ Deleted temp file: {file_path}")

        # Create job record in database
        print(f"DEBUG: Creating job record for {job_id}")
        supabase_client.table("jobs").insert({
            "id": job_id,
            "user_id": user_id,
            "organization_id": organization_id,
            "status": "processing",
            "input_video": input_video_data,  # Store full upload response object
        }).execute()
        print(f"✓ Created job record: {job_id}")

        # Trigger Celery task with the storage path
        task = transcribe_video.apply_async(
            args=[storage_path, job_id],  # Pass path instead of URL
            kwargs={"language": language},
            task_id=job_id
        )

        return TranscriptionResponse(
            job_id=job_id,
            status="PENDING",
            message="Transcription task started successfully"
        )

    except Exception as e:
        # Clean up temp file if anything fails
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(
            status_code=500, detail=f"Failed to start transcription: {str(e)}")


@router.get("/status/{job_id}", response_model=TranscriptionStatusResponse)
async def get_transcription_status(job_id: str) -> TranscriptionStatusResponse:
    """
    Check the status of a transcription task.

    Returns the current status and result if completed.
    """
    task = AsyncResult(job_id, app=celery_app)

    if task.state == "PENDING":
        return TranscriptionStatusResponse(
            job_id=job_id,
            status="PENDING",
            result=None
        )
    elif task.state == "PROGRESS":
        return TranscriptionStatusResponse(
            job_id=job_id,
            status="PROGRESS",
            result=None
        )
    elif task.state == "SUCCESS":
        result_data = task.result

        # Clean up uploaded file after successful processing
        try:
            # Find and delete the uploaded file
            for file_path in UPLOAD_DIR.glob(f"{job_id}.*"):
                file_path.unlink()
        except Exception:
            pass  # Ignore cleanup errors

        if result_data.get("status") == "COMPLETED":
            return TranscriptionStatusResponse(
                job_id=job_id,
                status="SUCCESS",
                result=TranscriptionResult(**result_data)
            )
        else:
            return TranscriptionStatusResponse(
                job_id=job_id,
                status="FAILED",
                error=result_data.get("message", "Unknown error")
            )
    elif task.state == "FAILURE":
        # Clean up uploaded file after failure
        try:
            for file_path in UPLOAD_DIR.glob(f"{job_id}.*"):
                file_path.unlink()
        except Exception:
            pass

        return TranscriptionStatusResponse(
            job_id=job_id,
            status="FAILED",
            error=str(task.info)
        )
    else:
        return TranscriptionStatusResponse(
            job_id=job_id,
            status=task.state,
            result=None
        )


@router.get("/stream/{job_id}")
async def stream_transcription_status(job_id: str):
    """
    Stream real-time status updates for a transcription task using Server-Sent Events.

    The client will receive updates as the task progresses through different states.
    """

    async def event_generator():
        last_state = None
        last_progress = None
        last_step = None
        no_update_count = 0

        while True:
            try:
                task = AsyncResult(job_id, app=celery_app)
                current_state = task.state

                # Get progress metadata - handle both dict and other formats
                progress_meta = {}
                if isinstance(task.info, dict):
                    progress_meta = task.info
                elif task.info and hasattr(task.info, 'get'):
                    try:
                        progress_meta = dict(task.info)
                    except Exception:
                        pass

                # Check if state changed or if there's progress update
                state_changed = current_state != last_state
                current_progress = progress_meta.get("progress", 0)
                current_step = progress_meta.get("step", "")
                progress_changed = current_progress != last_progress
                step_changed = current_step != last_step

                # Send update if anything changed, or send heartbeat every 5 seconds if task is still running
                if state_changed or progress_changed or step_changed or (current_state == "PROGRESS" and no_update_count >= 5):
                    last_state = current_state
                    last_progress = current_progress
                    last_step = current_step
                    no_update_count = 0

                    # Prepare event data
                    event_data = {
                        "job_id": job_id,
                        "status": current_state,
                        "timestamp": asyncio.get_event_loop().time()
                    }

                    # Add progress metadata if available
                    if progress_meta:
                        event_data["progress"] = progress_meta.get("progress", 0)
                        event_data["step"] = progress_meta.get("step", "")

                    # Add result data for completed tasks
                    if current_state == "SUCCESS":
                        result_data = task.result
                        if result_data and result_data.get("status") == "COMPLETED":
                            event_data["result"] = {
                                "language": result_data.get("language"),
                                "segments_count": len(result_data.get("segments", []))
                            }

                        yield {
                            "event": "complete",
                            "data": json.dumps(event_data)
                        }
                        return  # Close stream on success

                    elif current_state == "FAILURE":
                        event_data["error"] = str(task.info)
                        yield {
                            "event": "error",
                            "data": json.dumps(event_data)
                        }
                        return  # Close stream on failure

                    else:
                        # Send progress update (or heartbeat)
                        yield {
                            "event": "progress",
                            "data": json.dumps(event_data)
                        }
                else:
                    no_update_count += 1

                # Wait before checking again (1 second interval for more responsive updates)
                await asyncio.sleep(1)
            except Exception as e:
                # Log error but continue polling
                print(f"Error in SSE event generator for job {job_id}: {str(e)}")
                await asyncio.sleep(1)

    return EventSourceResponse(event_generator())


@router.delete("/{job_id}")
async def delete_transcription(job_id: str):
    """
    Delete a transcription job and cancel if still in progress.

    This will:
    - Cancel the Celery task if it's still running
    - Delete uploaded video file
    - Delete transcription JSON from Supabase Storage (if exists)
    - Delete job record from database
    """
    try:
        # Get the Celery task
        task = AsyncResult(job_id, app=celery_app)

        # Cancel task if it's still running
        if task.state in ["PENDING", "PROGRESS", "STARTED"]:
            task.revoke(terminate=True, signal='SIGKILL')
            print(f"✓ Cancelled task {job_id}")

        # Clean up uploaded file
        try:
            for file_path in UPLOAD_DIR.glob(f"{job_id}.*"):
                file_path.unlink()
                print(f"✓ Deleted uploaded file: {file_path}")
        except Exception as e:
            print(f"⚠ Error deleting uploaded file: {str(e)}")

        # Delete from Supabase Storage and Database if client is available
        print(
            f"DEBUG: Supabase client available: {supabase_client is not None}")

        if supabase_client:
            try:
                print(f"DEBUG: Fetching job record for {job_id}")
                # Get job record to find video URL
                job_response = supabase_client.table("jobs").select(
                    "*").eq("id", job_id).single().execute()
                print(f"DEBUG: Job response: {job_response.data is not None}")

                if job_response.data:
                    job_data = job_response.data
                    print(f"DEBUG: Got job data: {job_data.get('id')}")

                    # Delete video file from storage if exists
                    if job_data.get("input_video_url"):
                        video_filename = job_data["input_video_url"].split(
                            "/")[-1]
                        print(
                            f"DEBUG: Attempting to delete video file: {video_filename}")
                        try:
                            supabase_client.storage.from_(
                                "videos").remove([video_filename])
                            print(f"✓ Deleted video file: {video_filename}")
                        except Exception as e:
                            print(f"⚠ Error deleting video file: {str(e)}")

                    # Delete transcription JSON from storage
                    json_filename = f"{job_id}_transcription.json"
                    print(
                        f"DEBUG: Attempting to delete transcription JSON: {json_filename}")
                    try:
                        supabase_client.storage.from_(
                            "videos").remove([json_filename])
                        print(f"✓ Deleted transcription JSON: {json_filename}")
                    except Exception as e:
                        print(f"⚠ Error deleting transcription JSON: {str(e)}")

                    # Delete job record from database
                    print(f"DEBUG: Attempting to delete job record: {job_id}")
                    delete_result = supabase_client.table(
                        "jobs").delete().eq("id", job_id).execute()
                    print(
                        f"✓ Deleted job record: {job_id}, result: {delete_result.data}")

                    return {
                        "success": True,
                        "message": "Transcription job deleted successfully",
                        "job_id": job_id
                    }
                else:
                    print(f"ERROR: Job not found: {job_id}")
                    raise HTTPException(
                        status_code=404, detail="Job not found")

            except HTTPException:
                raise
            except Exception as e:
                print(f"ERROR: Exception in delete operation: {str(e)}")
                import traceback
                traceback.print_exc()
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to delete from database/storage: {str(e)}"
                )
        else:
            # If no Supabase client, just cancel the task
            print(f"⚠ No Supabase client - returning without database cleanup")
            return {
                "success": True,
                "message": "Task cancelled (database cleanup skipped - Supabase not configured)",
                "job_id": job_id
            }

    except HTTPException:
        raise
    except Exception as e:
        print(f"ERROR: Unexpected exception in delete_transcription: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete transcription: {str(e)}"
        )
