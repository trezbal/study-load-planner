"""Az adatbázis és a terhelésszámítás összekötésének ellenőrzése."""

from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.init_db import initialize_database
from backend.models.subject import Subject
from backend.models.task import Task, TaskType
from backend.services.planning import DeadlineLoad, WorkloadAnalysis
from backend.services.planning_service import PlanningService


def test_planning_service_analyzes_stored_tasks_without_modifying_them():
    reference = date(2026, 11, 22)
    deadline = date(2026, 11, 26)
    overdue = date(2026, 11, 21)
    engine = create_engine("sqlite://")
    try:
        initialize_database(engine)
        with Session(engine) as session:
            assert PlanningService(session).analyze(
                Decimal(2), reference
            ) == WorkloadAnalysis((), (), ())

            session.add(Subject(id=1, name="Programozás"))
            session.flush()
            # ID, határidő, munkaórák, fontosság, készültség.
            records = [
                (1, deadline, Decimal(7), 1, False),
                (2, deadline, Decimal(6), 5, False),
                (3, overdue, Decimal(1), 1, False),
                (4, deadline, Decimal(100), 1, True),
            ]
            for task_id, due, hours, importance, completed in records:
                session.add(Task(
                    id=task_id,
                    subject_id=1,
                    title=f"Feladat {task_id}",
                    task_type=TaskType.EXAM,
                    deadline=due,
                    remaining_hours=hours,
                    importance=importance,
                    is_completed=completed,
                ))
            session.commit()

        with Session(engine) as session:
            result = PlanningService(session).analyze(Decimal(2), reference)

            assert [task.task_id for task in result.ordered_tasks] == [3, 2, 1]
            assert [task.task_id for task in result.overdue_tasks] == [3]
            # 1 lejárt óra + 6 + 7 óra munka; öt nap × 2 óra kapacitás.
            assert result.deadlines == (
                DeadlineLoad(overdue, Decimal(1), Decimal(0), Decimal(1)),
                DeadlineLoad(deadline, Decimal(14), Decimal(10), Decimal(4)),
            )
            stored = session.execute(select(
                Task.id, Task.deadline, Task.remaining_hours,
                Task.importance, Task.is_completed,
            ).order_by(Task.id)).all()
            assert list(stored) == records
    finally:
        engine.dispose()
