from fastapi import APIRouter, status
from . import models, service

router = APIRouter(
    prefix="/todos",
    tags=["Todos"]
)


@router.post("/", response_model=models.TodoResponse, status_code=status.HTTP_201_CREATED)
def create_todo(todo: models.TodoCreate):
    return service.create_todo(todo)
