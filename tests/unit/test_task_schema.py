"""A feladatfelvitel szabályai adatbázis nélkül."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.models.task import TaskType
from backend.schemas.task import TaskCreate

TASK_INPUT = {
    "subject_id": 1,
    "title": "  Első ZH  ",
    "task_type": "zh",
    "deadline": "2026-11-30",
    "remaining_hours": "2.50",
}


def test_task_create_normalizes_input_and_sets_defaults():
    task = TaskCreate.model_validate(TASK_INPUT)

    assert task.title == "Első ZH"
    assert task.task_type is TaskType.EXAM
    assert task.deadline == date(2026, 11, 30)
    assert task.remaining_hours == Decimal("2.50")
    assert task.importance == 1
    assert task.is_completed is False


def test_task_create_accepts_highest_importance():
    task = TaskCreate.model_validate(TASK_INPUT | {"importance": 5})

    assert task.importance == 5


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("subject_id", 0),
        ("title", "   "),
        ("task_type", "vizsga"),
        ("deadline", "2026-11-31"),
        ("remaining_hours", "-1"),
        ("remaining_hours", "1.235"),
        ("importance", 0),
        ("importance", 6),
    ],
)
def test_task_create_rejects_invalid_field(field, value):
    with pytest.raises(ValidationError) as error:
        TaskCreate.model_validate(TASK_INPUT | {field: value})

    assert error.value.errors()[0]["loc"] == (field,)
