import os
import uuid
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from celery.result import AsyncResult
from typing import Optional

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


@router.post("", response_model=TranscriptionResponse)
async def create_transcription(
    file: UploadFile = File(..., description="Video file to transcribe"),
    language: Optional[str] = Form(
        None, description="Language code (e.g., 'en', 'es', 'fr')")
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
        # Save uploaded file
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)

        # Trigger Celery task
        task = transcribe_video.apply_async(
            args=[str(file_path), job_id],
            kwargs={"language": language},
            task_id=job_id
        )

        return TranscriptionResponse(
            job_id=job_id,
            status="PENDING",
            message="Transcription task started successfully"
        )

    except Exception as e:
        # Clean up file if task creation fails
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
