"""Tényleges API → service → elkülönített adatbázis → JSON adatút."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import get_session
from backend.init_db import initialize_database
from backend.main import app
from backend.models.subject import Subject


@pytest.fixture
def client_and_engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    initialize_database(engine)

    def session_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    try:
        with TestClient(app) as client:
            yield client, engine
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_get_subjects_returns_empty_list(client_and_engine):
    client, _ = client_and_engine

    response = client.get("/subjects")

    assert response.status_code == 200
    assert response.json() == []


def test_get_subjects_returns_names_in_order_without_changing_data(client_and_engine):
    client, engine = client_and_engine
    with Session(engine) as session:
        session.add_all([
            Subject(id=1, name="Programozás"),
            Subject(id=2, name="Adatbázisok"),
        ])
        session.commit()

    response = client.get("/subjects")

    assert response.status_code == 200
    assert response.json() == [
        {"id": 2, "name": "Adatbázisok"},
        {"id": 1, "name": "Programozás"},
    ]
    with Session(engine) as session:
        rows = session.execute(select(Subject.id, Subject.name).order_by(Subject.id))
        assert list(rows) == [(1, "Programozás"), (2, "Adatbázisok")]


def test_get_subjects_returns_safe_error_when_table_is_missing(client_and_engine):
    client, engine = client_and_engine
    Subject.__table__.drop(engine)

    response = client.get("/subjects")

    assert response.status_code == 503
    assert response.json() == {"detail": "A tantárgyak jelenleg nem kérdezhetők le."}
