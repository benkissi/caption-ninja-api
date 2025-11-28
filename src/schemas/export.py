"""Schemas for video export endpoints."""
from pydantic import BaseModel
from typing import Optional, Dict, Any


class ExportResponse(BaseModel):
    """Response for export request."""
    job_id: str
    status: str
    message: str


class ExportStatusResponse(BaseModel):
    """Response for export status check."""
    job_id: str
    status: str
    step: Optional[str] = None
    progress: Optional[int] = None
    output_video_url: Optional[str] = None
    error: Optional[str] = None


class ExportRequest(BaseModel):
    """Request body for export with optional caption settings override."""
    caption_settings: Optional[Dict[str, Any]] = None

