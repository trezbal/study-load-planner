"""A feladatfelvitel bemeneti sémája és az API válaszsémája."""

from datetime import date
from decimal import Decimal

from pydantic import AliasPath, BaseModel, ConfigDict, Field

from backend.models.task import TaskType


class TaskCreate(BaseModel):
    """A feladatfelvitel adatai; az azonosítót az adatbázis adja."""

    model_config = ConfigDict(str_strip_whitespace=True)

    subject_id: int = Field(strict=True, gt=0, le=2_147_483_647)
    title: str = Field(min_length=1, max_length=200)
    task_type: TaskType
    deadline: date
    remaining_hours: Decimal = Field(ge=0, max_digits=8, decimal_places=2)
    importance: int = Field(default=1, strict=True, ge=1, le=5)
    is_completed: bool = Field(default=False, strict=True)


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
