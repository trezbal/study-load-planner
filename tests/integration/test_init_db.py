"""Az inicializálás újrafuttathatósága és az adatok megőrzése."""

from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from backend.init_db import initialize_database
from backend.models.subject import Subject
from backend.models.task import Task, TaskType


def test_initialization_creates_table_and_preserves_existing_data(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'initialization.sqlite'}")
    try:
        # Egy korábbi telepítésben még csak a tantárgytábla létezik.
        Subject.__table__.create(engine)
        assert not inspect(engine).has_table("tasks")

        with Session(engine) as session:
            subject = Subject(name="Programozás")
            session.add(subject)
            session.commit()
            subject_id = subject.id

        initialize_database(engine)
        assert inspect(engine).has_table("tasks")
        foreign_key, = inspect(engine).get_foreign_keys("tasks")
        assert foreign_key["constrained_columns"] == ["subject_id"]
        assert foreign_key["referred_table"] == "subjects"
        assert foreign_key["referred_columns"] == ["id"]

        with Session(engine) as session:
            saved = session.get(Subject, subject_id)
            assert saved is not None
            assert saved.name == "Programozás"
            task = Task(
                subject_id=subject_id,
                title="Első ZH",
                task_type=TaskType.EXAM,
                deadline=date(2026, 11, 30),
                remaining_hours=Decimal("2.50"),
            )
            session.add(task)
            session.commit()
            task_id = task.id

        initialize_database(engine)

        with Session(engine) as session:
            saved_task = session.get(Task, task_id)
            assert saved_task is not None
            assert saved_task.subject_id == subject_id
            assert saved_task.task_type is TaskType.EXAM
            assert saved_task.remaining_hours == Decimal("2.50")
    finally:
        engine.dispose()
