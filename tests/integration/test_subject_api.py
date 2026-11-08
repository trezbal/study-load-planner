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


@pytest.mark.parametrize(
    ("name", "expected"),
    [("  Programozás  ", "Programozás"), ("a" * 200, "a" * 200)],
)
def test_post_subject_persists_and_can_be_listed(client_and_engine, name, expected):
    client, engine = client_and_engine

    response = client.post("/subjects", json={"name": name})

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "name"}
    assert isinstance(body["id"], int)
    assert body["id"] > 0
    assert body["name"] == expected

    with Session(engine) as session:
        saved = session.get(Subject, body["id"])
        assert saved is not None
        assert saved.name == expected

    listed = client.get("/subjects")
    assert listed.status_code == 200
    assert listed.json() == [body]


@pytest.mark.parametrize(
    "payload",
    [{}, {"name": ""}, {"name": " \t\n "}, {"name": "a" * 201},
     {"name": None}, {"name": 123}, {"name": True}],
)
def test_post_invalid_subject_does_not_write_database(client_and_engine, payload):
    client, engine = client_and_engine

    response = client.post("/subjects", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "name"]
    with Session(engine) as session:
        assert session.scalars(select(Subject)).all() == []


def test_post_subject_returns_safe_error_when_table_is_missing(client_and_engine):
    client, engine = client_and_engine
    Subject.__table__.drop(engine)

    response = client.post("/subjects", json={"name": "Programozás"})

    assert response.status_code == 503
    assert response.json() == {"detail": "A tantárgy jelenleg nem menthető."}


def test_patch_subject_renames_only_selected_record(client_and_engine):
    client, engine = client_and_engine
    with Session(engine) as session:
        session.add_all([
            Subject(id=1, name="Programozas"),
            Subject(id=2, name="Adatbázisok"),
        ])
        session.commit()

    response = client.patch("/subjects/1", json={"name": "  Programozás  "})

    assert response.status_code == 200
    assert response.json() == {"id": 1, "name": "Programozás"}
    with Session(engine) as session:
        assert session.get(Subject, 1).name == "Programozás"
        assert session.get(Subject, 2).name == "Adatbázisok"
        assert len(session.scalars(select(Subject)).all()) == 2
    assert client.get("/subjects").json() == [
        {"id": 2, "name": "Adatbázisok"},
        {"id": 1, "name": "Programozás"},
    ]


def test_patch_missing_subject_returns_404_without_creating_record(client_and_engine):
    client, engine = client_and_engine

    response = client.patch("/subjects/999", json={"name": "Programozás"})

    assert response.status_code == 404
    assert response.json() == {"detail": "A tantárgy nem található."}
    with Session(engine) as session:
        assert session.scalars(select(Subject)).all() == []


@pytest.mark.parametrize(
    "payload",
    [{}, {"name": ""}, {"name": " \t\n "}, {"name": "a" * 201},
     {"name": None}, {"name": 123}],
)
def test_patch_invalid_name_preserves_existing_subject(client_and_engine, payload):
    client, engine = client_and_engine
    with Session(engine) as session:
        session.add(Subject(id=1, name="Programozás"))
        session.commit()

    response = client.patch("/subjects/1", json=payload)

    assert response.status_code == 422
    with Session(engine) as session:
        assert session.get(Subject, 1).name == "Programozás"


@pytest.mark.parametrize("subject_id", [0, -1, "abc"])
def test_patch_invalid_id_returns_422(client_and_engine, subject_id):
    client, _ = client_and_engine
    response = client.patch(f"/subjects/{subject_id}", json={"name": "Programozás"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "subject_id"]


def test_patch_subject_returns_safe_error_when_table_is_missing(client_and_engine):
    client, engine = client_and_engine
    Subject.__table__.drop(engine)

    response = client.patch("/subjects/1", json={"name": "Programozás"})

    assert response.status_code == 503
    assert response.json() == {"detail": "A tantárgy jelenleg nem módosítható."}
