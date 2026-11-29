"""Feladatlistázás és felvitel elkülönített adatbázissal."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import get_session
from backend.init_db import initialize_database
from backend.main import app
from backend.models.subject import Subject
from backend.models.task import Task, TaskType


@pytest.fixture
def client_and_engine(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    def session_override():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    try:
        initialize_database(engine)
        with TestClient(app) as client:
            yield client, engine
    finally:
        engine.dispose()

def test_get_tasks_includes_subject_id_and_name(client_and_engine):
    client, engine = client_and_engine
    empty = client.get("/tasks")
    assert empty.status_code == 200
    assert empty.json() == []

    with Session(engine) as session:
        session.add(Task(
            id=1,
            subject=Subject(id=7, name="Programozás"),
            title="Első ZH",
            task_type=TaskType.EXAM,
            deadline=date(2026, 11, 30),
            remaining_hours=Decimal("2.50"),
        ))
        session.commit()

    response = client.get("/tasks")

    assert response.status_code == 200
    assert response.json() == [{
        "id": 1,
        "subject_id": 7,
        "subject_name": "Programozás",
        "title": "Első ZH",
        "task_type": "zh",
        "deadline": "2026-11-30",
        "remaining_hours": "2.50",
        "importance": 1,
        "is_completed": False,
    }]


TASK_PAYLOAD = {
    "subject_id": 7,
    "title": "  Első ZH  ",
    "task_type": "zh",
    "deadline": "2026-11-30",
    "remaining_hours": "2.50",
}


@pytest.mark.parametrize("completed", [False, True])
def test_post_task_persists_and_can_be_listed(client_and_engine, completed):
    client, engine = client_and_engine
    with Session(engine) as session:
        session.add(Subject(id=7, name="Programozás"))
        session.commit()

    response = client.post("/tasks", json=TASK_PAYLOAD | {"is_completed": completed})

    assert response.status_code == 201
    task = response.json()
    assert task["title"] == "Első ZH"
    assert task["subject_id"] == 7
    assert task["subject_name"] == "Programozás"
    assert task["is_completed"] is completed
    expected_hours = Decimal("0.00") if completed else Decimal("2.50")
    with Session(engine) as session:
        saved = session.get(Task, task["id"])
        assert saved is not None
        assert saved.subject_id == 7
        assert saved.remaining_hours == expected_hours
        assert saved.is_completed is completed
    assert client.get("/tasks").json() == [task]


@pytest.mark.parametrize(("payload", "status"), [
    (TASK_PAYLOAD, 404),
    (TASK_PAYLOAD | {"importance": 6}, 422),
])
def test_post_task_rejects_invalid_request_without_writing(
    client_and_engine, payload, status,
):
    client, engine = client_and_engine

    response = client.post("/tasks", json=payload)

    assert response.status_code == status
    with Session(engine) as session:
        assert session.scalars(select(Task)).all() == []


def test_patch_task_updates_fields_and_zeroes_completed_tasks(client_and_engine):
    client, engine = client_and_engine
    with Session(engine) as session:
        session.add(Subject(id=7, name="Programozás"))
        session.commit()
    original = client.post("/tasks", json=TASK_PAYLOAD).json()
    path = f"/tasks/{original['id']}"

    zero_hours = client.patch(path, json={"remaining_hours": 0})
    assert zero_hours.status_code == 200
    assert zero_hours.json() == original | {"remaining_hours": "0.00"}

    restored_hours = client.patch(path, json={"remaining_hours": "2.50"})
    assert restored_hours.status_code == 200
    assert restored_hours.json() == original

    completed = client.patch(path, json={"is_completed": True})
    assert completed.status_code == 200
    assert completed.json() == original | {"is_completed": True, "remaining_hours": "0.00"}

    conflicting_hours = client.patch(path, json={"remaining_hours": "5.00"})
    assert conflicting_hours.status_code == 200
    assert conflicting_hours.json() == completed.json()

    completed_together = client.patch(path, json={"is_completed": True, "remaining_hours": "3.50"})
    assert completed_together.status_code == 200
    assert completed_together.json() == completed.json()

    reopened = client.patch(path, json={"is_completed": False})
    assert reopened.status_code == 200
    assert reopened.json() == completed.json() | {"is_completed": False}

    resumed = client.patch(path, json={"is_completed": False, "remaining_hours": "1.50"})
    assert resumed.status_code == 200
    assert resumed.json() == reopened.json() | {"remaining_hours": "1.50"}
    with Session(engine) as session:
        saved = session.get(Task, original["id"])
        assert saved.remaining_hours == Decimal("1.50")
        assert saved.is_completed is False
    assert client.get("/tasks").json() == [resumed.json()]


@pytest.mark.parametrize(("payload", "status"), [
    ({"is_completed": True}, 404),
    ({}, 422),
    ({"remaining_hours": None}, 422),
    ({"remaining_hours": -1}, 422),
    ({"title": "Új cím"}, 422),
])
def test_patch_task_rejects_missing_task_or_invalid_changes(
    client_and_engine, payload, status,
):
    client, _ = client_and_engine

    response = client.patch("/tasks/999", json=payload)

    assert response.status_code == status
