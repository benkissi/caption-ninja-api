from fastapi import HTTPException


class TodoError(HTTPException):
    """Base exception for todo-related errors"""
    pass


class TodoCreationError(TodoError):
    def __init__(self, error: str):
        super().__init__(status_code=500,
                         detail=f"Failed to create todo: {error}")
