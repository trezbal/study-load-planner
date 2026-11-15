"""A feladatmentés és listázás próbája elkülönített adatbázisban."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.init_db import initialize_database
from backend.models.subject import Subject
from backend.models.task import TaskType
from backend.schemas.task import TaskCreate
from backend.services.task import SubjectNotFoundError, create_task, list_tasks


@pytest.fixture
def engine():
    database = create_engine("sqlite://")
    try:
        initialize_database(database)
        yield database
    finally:
        database.dispose()


def test_create_task_persists_and_list_returns_saved_tasks(engine):
    with Session(engine) as session:
        subject = Subject(name="Programozás")
        session.add(subject)
        session.commit()
        data = TaskCreate(
            subject_id=subject.id,
            title="Első ZH",
            task_type=TaskType.EXAM,
            deadline=date(2026, 11, 30),
            remaining_hours=Decimal("2.50"),
            importance=5,
        )
        first_id = create_task(session, data).id
        second_id = create_task(session, data.model_copy(update={"title": "Második ZH"})).id

    with Session(engine) as session:
        first, second = list_tasks(session)
        assert first.id == first_id < second_id == second.id
        assert first.subject_id == data.subject_id
        assert first.title == "Első ZH"
        assert first.task_type is TaskType.EXAM
        assert first.deadline == date(2026, 11, 30)
        assert first.remaining_hours == Decimal("2.50")
        assert first.importance == 5
        assert first.is_completed is False
        assert second.title == "Második ZH"


def test_create_task_rejects_missing_subject_without_saving(engine):
    data = TaskCreate(
        subject_id=999,
        title="Első ZH",
        task_type=TaskType.EXAM,
        deadline=date(2026, 11, 30),
        remaining_hours=Decimal("2.50"),
    )

    with Session(engine) as session:
        with pytest.raises(SubjectNotFoundError):
            create_task(session, data)

    with Session(engine) as session:
        assert list_tasks(session) == []
