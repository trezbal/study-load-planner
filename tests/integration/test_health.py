"""Állapotellenőrzés valódi tesztadatbázissal és kapcsolati hiba esetén."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import get_session
from backend.main import app


def test_database_health_with_isolated_database() -> None:
    """A health útvonal valódi SQL-lekérdezést futtat a tesztadatbázison."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    def session_override():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    try:
        with TestClient(app) as client:
            response = client.get("/health/db")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "component": "database"}
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_database_failure_returns_safe_error() -> None:
    """Adatbázishibánál 503 érkezzen kapcsolati titkok nélkül."""
    class UnavailableSession:
        def execute(self, statement):
            raise OperationalError("SELECT 1", {}, Exception("private-connection-data"))

    app.dependency_overrides[get_session] = lambda: UnavailableSession()
    try:
        with TestClient(app) as client:
            response = client.get("/health/db")
        assert response.status_code == 503
        assert response.json() == {"detail": "Az adatbázis jelenleg nem elérhető."}
        assert "private-connection-data" not in response.text
    finally:
        app.dependency_overrides.clear()
