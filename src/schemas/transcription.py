from pydantic import BaseModel
from typing import Optional, List


class WordAlignment(BaseModel):
    """Word-level timestamp alignment."""
    word: str
    start: float
    end: float
    score: Optional[float] = None


class TranscriptionSegment(BaseModel):
    """Individual transcription segment with text and timestamps."""
    start: float
    end: float
    text: str
    words: Optional[List[WordAlignment]] = None
    speaker: Optional[str] = None


class TranscriptionResult(BaseModel):
    """Complete transcription result."""
    job_id: str
    status: str
    language: str
    segments: List[TranscriptionSegment]
    message: Optional[str] = None


class TranscriptionResponse(BaseModel):
    """Response for transcription request."""
    job_id: str
    status: str
    message: str


class TranscriptionStatusResponse(BaseModel):
    """Response for transcription status check."""
    job_id: str
    status: str
    result: Optional[TranscriptionResult] = None
    error: Optional[str] = None
