"""A terheléselemzés bemeneti és válaszsémái."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PlanningRequest(BaseModel):
    """A számításhoz szükséges kezdőnap és pozitív napi kapacitás."""

    reference_date: date
    daily_capacity_hours: Decimal = Field(gt=0)


class PlanningTaskRead(BaseModel):
    """A számításban szereplő feladat adatai."""

    model_config = ConfigDict(from_attributes=True)

    task_id: int
    deadline: date
    remaining_hours: Decimal
    importance: int
    is_completed: bool


class DeadlineLoadRead(BaseModel):
    """Az adott nap feladatainak ideje, összesített órák, kapacitás és hiány."""

    model_config = ConfigDict(from_attributes=True)

    deadline: date
    required_hours: Decimal
    available_hours: Decimal
    shortage_hours: Decimal
    task_hours: Decimal


class PlanningResponse(BaseModel):
    """A terheléselemzés teljes, JSON-ként visszaadott eredménye."""

    model_config = ConfigDict(from_attributes=True)

    ordered_tasks: list[PlanningTaskRead]
    overdue_tasks: list[PlanningTaskRead]
    deadlines: list[DeadlineLoadRead]
