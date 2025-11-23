from .models import TodoCreate, TodoResponse
from ....exceptions import TodoCreationError
from ....entities.todo import Todo


def create_todo(todo: TodoCreate) -> TodoResponse:
    try:
        new_todo = Todo(**todo.model_dump())
        return TodoResponse(**new_todo.__dict__)
    except Exception as e:
        raise TodoCreationError(str(e)) from e
