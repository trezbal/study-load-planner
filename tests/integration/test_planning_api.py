"""Az elemzési végpont teljes adatútja, helyi tesztadatbázissal."""

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import get_session
from backend.init_db import initialize_database
from backend.main import app
from backend.models.subject import Subject
from backend.models.task import Task, TaskType


def test_planning_api_analyzes_database_tasks_and_validates_capacity(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    def session_override():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    payload = {"reference_date": "2026-11-22", "daily_capacity_hours": "2"}
    try:
        initialize_database(engine)
        with TestClient(app) as client:
            empty = client.post("/planning/analyze", json=payload)
            assert empty.status_code == 200
            assert empty.json() == {
                "ordered_tasks": [], "overdue_tasks": [], "deadlines": [],
            }

            with Session(engine) as session:
                session.add(Subject(id=1, name="Programozás"))
                session.flush()
                for task_id, hours, importance, completed in [
                    (1, Decimal(7), 1, False),
                    (2, Decimal(6), 5, False),
                    (3, Decimal(100), 1, True),
                ]:
                    session.add(Task(
                        id=task_id, subject_id=1, title=f"Feladat {task_id}",
                        task_type=TaskType.EXAM, deadline=date(2026, 11, 26),
                        remaining_hours=hours, importance=importance,
                        is_completed=completed,
                    ))
                session.add(Task(
                    id=4, subject_id=1, title="Lejárt feladat",
                    task_type=TaskType.EXAM, deadline=date(2026, 11, 21),
                    remaining_hours=Decimal(50), is_completed=False,
                ))
                session.commit()

            response = client.post("/planning/analyze", json=payload)

            assert response.status_code == 200
            assert response.json() == {
                "ordered_tasks": [
                    {"task_id": 2, "deadline": "2026-11-26", "remaining_hours": "6.00",
                     "importance": 5, "is_completed": False},
                    {"task_id": 1, "deadline": "2026-11-26", "remaining_hours": "7.00",
                     "importance": 1, "is_completed": False},
                ],
                "overdue_tasks": [{
                    "task_id": 4, "deadline": "2026-11-21", "remaining_hours": "50.00",
                    "importance": 1, "is_completed": False,
                }],
                "deadlines": [{
                    "deadline": "2026-11-26", "required_hours": "13.00",
                    "available_hours": "10", "shortage_hours": "3.00",
                    "task_hours": "13.00",
                }],
            }
            invalid = client.post(
                "/planning/analyze", json=payload | {"daily_capacity_hours": 0}
            )
            assert invalid.status_code == 422
            with Session(engine) as session:
                records = session.execute(select(
                    Task.id, Task.remaining_hours, Task.is_completed,
                ).order_by(Task.id)).all()
                assert list(records) == [
                    (1, Decimal(7), False), (2, Decimal(6), False), (3, Decimal(100), True),
                    (4, Decimal(50), False),
                ]
    finally:
        engine.dispose()
