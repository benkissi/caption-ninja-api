from fastapi import APIRouter
from .todos.controller import router as todos_router
from .transcription.controller import router as transcription_router

# Create v1 API router
router = APIRouter(prefix="/v1")

# Include all v1 feature routers
router.include_router(todos_router)
router.include_router(transcription_router)
