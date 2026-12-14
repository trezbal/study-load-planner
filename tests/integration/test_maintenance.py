"""Írástiltás a teljes API-n, valódi szolgáltatásokkal és elkülönített adatbázissal."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import get_session
from backend.init_db import initialize_database
from backend.main import app


def test_maintenance_blocks_writes_but_keeps_planning_available(monkeypatch):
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
            assert client.get("/health").headers["X-Maintenance-Mode"] == "false"
            subject = client.post("/subjects", json={"name": "Analízis"}).json()
            payload = {
                "subject_id": subject["id"], "title": "ZH", "task_type": "zh",
                "deadline": "2026-12-17", "remaining_hours": "3.00",
            }
            task = client.post("/tasks", json=payload).json()

        monkeypatch.setenv("MAINTENANCE_MODE", "true")
        with TestClient(app) as client:
            for response in (
                client.post("/subjects", json={"name": "Algebra"}),
                client.patch(f"/subjects/{subject['id']}", json={"name": "Új név"}),
                client.post("/tasks", json=payload),
                client.patch(f"/tasks/{task['id']}", json={"is_completed": True}),
            ):
                assert response.status_code == 503
                assert response.headers["X-Maintenance-Mode"] == "true"
                assert "karbantartás" in response.json()["detail"]

            assert client.get("/subjects").json() == [subject]
            assert client.get("/tasks").json() == [task]
            health = client.get("/health")
            assert health.status_code == 200
            assert health.headers["X-Maintenance-Mode"] == "true"
            assert health.headers["Cache-Control"] == "no-store"
            assert client.get("/health/db").status_code == 200
            analysis = client.post("/planning/analyze", json={
                "reference_date": "2026-12-17", "daily_capacity_hours": 2,
            })
            assert analysis.status_code == 200
            assert analysis.json()["deadlines"][0]["shortage_hours"] == "1.00"

        with TestClient(app) as client:
            assert client.post("/subjects", json={"name": "Algebra"}).status_code == 503

        monkeypatch.setenv("MAINTENANCE_MODE", "false")
        with TestClient(app) as client:
            assert client.get("/health").headers["X-Maintenance-Mode"] == "false"
            assert client.post("/subjects", json={"name": "Algebra"}).status_code == 201
    finally:
        engine.dispose()
