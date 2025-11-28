"""Export controller for video export endpoints."""
import os
from fastapi import APIRouter, HTTPException
from celery.result import AsyncResult
from typing import Optional
from supabase import create_client, Client
import asyncio
import json
from sse_starlette.sse import EventSourceResponse

from src.schemas.export import (
    ExportResponse,
    ExportStatusResponse,
    ExportRequest,
)
from src.celery_worker import celery_app, export_video_with_captions

router = APIRouter(prefix="/export", tags=["export"])

# Initialize Supabase client for API operations
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")

supabase_client: Client | None = None
if SUPABASE_URL and SUPABASE_SERVICE_KEY:
    try:
        supabase_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
        print("✓ Export API Supabase client initialized successfully")
    except Exception as e:
        print(f"✗ Failed to initialize Export API Supabase client: {str(e)}")
else:
    print("⚠ Supabase credentials not found in Export API. Database operations will be skipped.")


@router.post("/{job_id}", response_model=ExportResponse)
async def create_export(
    job_id: str,
    request: Optional[ExportRequest] = None
) -> ExportResponse:
    """
    Start video export with captions for a transcribed video.
    
    Args:
        job_id: Job ID of the transcribed video
        request: Optional export request with caption settings override
    
    Returns:
        ExportResponse with job_id and status
    """
    if not supabase_client:
        raise HTTPException(
            status_code=500,
            detail="Supabase client not available"
        )
    
    try:
        # Validate job exists and has transcription
        job_response = supabase_client.table("jobs").select("*").eq("id", job_id).single().execute()
        
        if not job_response.data:
            raise HTTPException(
                status_code=404,
                detail=f"Job {job_id} not found"
            )
        
        job_data = job_response.data
        
        # Check if job has transcription
        if not job_data.get("caption_json"):
            raise HTTPException(
                status_code=400,
                detail=f"Job {job_id} does not have transcription. Please transcribe the video first."
            )
        
        # Check if job is already completed/rendering
        current_status = job_data.get("status")
        if current_status == "rendering":
            raise HTTPException(
                status_code=400,
                detail=f"Job {job_id} is already being exported"
            )
        
        # Extract caption settings from request or use defaults
        caption_settings = None
        if request and request.caption_settings:
            caption_settings = request.caption_settings
        
        # Trigger Celery task
        task = export_video_with_captions.apply_async(
            args=[job_id],
            kwargs={"caption_settings": caption_settings},
            task_id=f"export_{job_id}"
        )
        
        return ExportResponse(
            job_id=job_id,
            status="PENDING",
            message="Export task started successfully"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to start export: {str(e)}"
        )


@router.get("/status/{job_id}", response_model=ExportStatusResponse)
async def get_export_status(job_id: str) -> ExportStatusResponse:
    """
    Check the status of a video export task.
    
    Args:
        job_id: Job ID to check export status for
    
    Returns:
        ExportStatusResponse with current status and progress
    """
    task_id = f"export_{job_id}"
    task = AsyncResult(task_id, app=celery_app)
    
    if task.state == "PENDING":
        return ExportStatusResponse(
            job_id=job_id,
            status="PENDING"
        )
    elif task.state == "PROGRESS":
        progress_meta = {}
        if isinstance(task.info, dict):
            progress_meta = task.info
        elif task.info and hasattr(task.info, 'get'):
            try:
                progress_meta = dict(task.info)
            except Exception:
                pass
        
        return ExportStatusResponse(
            job_id=job_id,
            status="PROGRESS",
            step=progress_meta.get("step", ""),
            progress=progress_meta.get("progress", 0)
        )
    elif task.state == "SUCCESS":
        result_data = task.result
        
        if result_data and result_data.get("status") == "COMPLETED":
            return ExportStatusResponse(
                job_id=job_id,
                status="SUCCESS",
                output_video_url=result_data.get("output_video_url"),
                progress=100
            )
        else:
            return ExportStatusResponse(
                job_id=job_id,
                status="FAILED",
                error=result_data.get("message", "Unknown error") if result_data else "Export failed"
            )
    elif task.state == "FAILURE":
        return ExportStatusResponse(
            job_id=job_id,
            status="FAILED",
            error=str(task.info) if task.info else "Export task failed"
        )
    else:
        return ExportStatusResponse(
            job_id=job_id,
            status=task.state
        )


@router.get("/stream/{job_id}")
async def stream_export_status(job_id: str):
    """
    Stream real-time status updates for an export task using Server-Sent Events.
    
    Args:
        job_id: Job ID to stream export status for
    """
    task_id = f"export_{job_id}"
    
    async def event_generator():
        last_state = None
        last_progress = None
        last_step = None
        no_update_count = 0
        
        while True:
            try:
                task = AsyncResult(task_id, app=celery_app)
                current_state = task.state
                
                # Get progress metadata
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
                
                # Send update if anything changed, or send heartbeat every 5 seconds
                if state_changed or progress_changed or step_changed or (current_state == "PROGRESS" and no_update_count >= 5):
                    last_state = current_state
                    last_progress = current_progress
                    last_step = current_step
                    no_update_count = 0
                    
                    # Prepare event data
                    event_data = {
                        "job_id": job_id,
                        "status": current_state,
                    }
                    
                    # Add progress metadata if available
                    if progress_meta:
                        event_data["progress"] = progress_meta.get("progress", 0)
                        event_data["step"] = progress_meta.get("step", "")
                    
                    # Add result data for completed tasks
                    if current_state == "SUCCESS":
                        result_data = task.result
                        # Check if the result indicates failure
                        if result_data and result_data.get("status") == "FAILED":
                            event_data["error"] = result_data.get("message", "Export failed")
                            yield {
                                "event": "error",
                                "data": json.dumps(event_data)
                            }
                            return  # Close stream on failure
                        elif result_data and result_data.get("status") == "COMPLETED":
                            event_data["output_video_url"] = result_data.get("output_video_url")
                            yield {
                                "event": "complete",
                                "data": json.dumps(event_data)
                            }
                            return  # Close stream on success
                        else:
                            # Unknown status, treat as error
                            event_data["error"] = result_data.get("message", "Export failed with unknown status") if result_data else "Export failed"
                            yield {
                                "event": "error",
                                "data": json.dumps(event_data)
                            }
                            return
                    
                    elif current_state == "FAILURE":
                        event_data["error"] = str(task.info) if task.info else "Export failed"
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
                
                # Wait before checking again (1 second interval)
                await asyncio.sleep(1)
            except Exception as e:
                # Log error but continue polling
                print(f"Error in SSE event generator for export job {job_id}: {str(e)}")
                await asyncio.sleep(1)
    
    return EventSourceResponse(event_generator())

