import enum
import uuid
from datetime import datetime, timezone
from typing import Optional


class Priority(enum.Enum):
    Normal = 0
    Low = 1
    Medium = 2
    High = 3
    Top = 4


class Todo:
    def __init__(
        self,
        title: str,
        description: str,
        due_date: Optional[datetime] = None,
        priority: Priority = Priority.Medium
    ) -> None:
        self.id = uuid.uuid4()
        self.title = title
        self.description = description
        self.due_date = due_date
        self.priority = priority
        self.is_completed = False
        self.completed_at: Optional[datetime] = None
        self.created_at = datetime.now(timezone.utc)
