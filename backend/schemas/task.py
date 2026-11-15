"""A feladat API válaszsémája."""

from datetime import date
from decimal import Decimal

from pydantic import AliasPath, BaseModel, ConfigDict, Field

from backend.models.task import TaskType


class TaskRead(BaseModel):
    """Egy feladat API-válasza, ORM-objektumból is előállítható."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    subject_id: int
    subject_name: str = Field(validation_alias=AliasPath("subject", "name"))
    title: str
    task_type: TaskType
    deadline: date
    remaining_hours: Decimal
    importance: int
    is_completed: bool
