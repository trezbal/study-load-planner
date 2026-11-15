"""Feladatok listázása az adatbázisból."""

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.models.task import Task


def list_tasks(session: Session) -> list[Task]:
    """Listázd a feladatokat növekvő azonosító szerint."""
    statement = select(Task).options(joinedload(Task.subject)).order_by(Task.id)
    return list(session.scalars(statement).all())
