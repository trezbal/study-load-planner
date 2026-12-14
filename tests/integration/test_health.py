"""Állapotellenőrzés valódi tesztadatbázissal és kapcsolati hiba esetén."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.database import database_fingerprint, get_session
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
        assert "X-Database-Fingerprint" not in response.headers
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_maintenance_reports_configured_and_connected_database_separately(monkeypatch):
    """A /health a konfigurációt, a /health/db a lekérdezést végző kapcsolatot mutatja."""
    monkeypatch.setenv("MAINTENANCE_MODE", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:fake@dpg-new/planner")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    # A valódi SELECT helyben fut, az Engine címét egy másik példányéval helyettesítjük.
    monkeypatch.setattr(engine, "url", engine.url.set(host="dpg-old", database="planner"))

    def session_override():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    try:
        with TestClient(app) as client:
            configured = client.get("/health")
            connected = client.get("/health/db")
        for response, host in ((configured, "dpg-new"), (connected, "dpg-old")):
            assert response.headers["X-Database-Fingerprint"] == database_fingerprint(host, "planner")
            assert response.headers["X-Maintenance-Mode"] == "true"
            assert response.headers["Cache-Control"] == "no-store"
            for value in (host, "fake", "planner"):
                assert value not in str(response.headers) + response.text
    finally:
        engine.dispose()


def test_backend_health_works_even_with_invalid_database_url(monkeypatch, caplog):
    monkeypatch.setenv("MAINTENANCE_MODE", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test:fake-password@dpg-test:bad-port/planner")
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert "X-Database-Fingerprint" not in response.headers
    assert "fake-password" not in response.text + caplog.text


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
