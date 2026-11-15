"""Feladatok mentése és listázása az adatbázisból."""

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from backend.models.subject import Subject
from backend.models.task import Task
from backend.schemas.task import TaskCreate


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
            remaining_hours=data.remaining_hours,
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
