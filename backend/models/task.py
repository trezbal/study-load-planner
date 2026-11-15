"""A tantárgyhoz tartozó ZH-k és beadandók adatbázismodellje."""

from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base
from backend.models.subject import Subject


class TaskType(StrEnum):
    """A választható feladattípusok."""

    EXAM = "zh"
    ASSIGNMENT = "beadando"


class Task(Base):
    """Egy feladat, amely pontosan egy tantárgyhoz tartozik."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("remaining_hours >= 0", name="ck_tasks_remaining_hours"),
        CheckConstraint("importance BETWEEN 1 AND 5", name="ck_tasks_importance"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("subjects.id"))
    subject: Mapped[Subject] = relationship()
    title: Mapped[str] = mapped_column(String(200))
    task_type: Mapped[TaskType] = mapped_column(
        Enum(
            TaskType,
            name="ck_tasks_task_type",
            values_callable=lambda types: [item.value for item in types],
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
        )
    )
    deadline: Mapped[date]
    remaining_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    importance: Mapped[int] = mapped_column(default=1)
    is_completed: Mapped[bool] = mapped_column(default=False)
