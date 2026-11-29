"""Feladatok mentése, listázása és módosítása."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from backend.models.subject import Subject
from backend.models.task import Task
from backend.schemas.task import TaskCreate, TaskUpdate


class SubjectNotFoundError(LookupError):
    """A feladathoz megadott tantárgy nem létezik."""


def create_task(session: Session, data: TaskCreate) -> Task:
    """Mentsd a feladatot egy létező tantárgyhoz, és add vissza az azonosítóját is."""
    try:
        if session.get(Subject, data.subject_id) is None:
            raise SubjectNotFoundError("A megadott tantárgy nem található.")

        task = Task(
            subject_id=data.subject_id,
            title=data.title,
            task_type=data.task_type,
            deadline=data.deadline,
            remaining_hours=Decimal("0.00") if data.is_completed else data.remaining_hours,
            importance=data.importance,
            is_completed=data.is_completed,
        )
        session.add(task)
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise

    session.refresh(task)
    return task


def list_tasks(session: Session) -> list[Task]:
    """Listázd a feladatokat növekvő azonosító szerint."""
    statement = select(Task).options(joinedload(Task.subject)).order_by(Task.id)
    return list(session.scalars(statement).all())


def update_task(session: Session, task_id: int, data: TaskUpdate) -> Task | None:
    """Módosítsd a megadott mezőket; elkészült feladatnál nullázd a hátralévő időt."""
    try:
        task = session.get(Task, task_id, options=[joinedload(Task.subject)])
        if task is None:
            return None

        if data.remaining_hours is not None:
            task.remaining_hours = data.remaining_hours
        if data.is_completed is not None:
            task.is_completed = data.is_completed
        if task.is_completed:
            task.remaining_hours = Decimal("0.00")

        session.commit()
        session.refresh(task)
    except SQLAlchemyError:
        session.rollback()
        raise
    return task
