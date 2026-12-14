"""A felhős visszaállítás próbája fiktív címekkel és elkülönített adatbázisokkal."""

import asyncio
from datetime import date
from decimal import Decimal
from unittest.mock import Mock

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.init_db import initialize_database
from backend.main import app
from backend.models.subject import Subject
from backend.models.task import Task, TaskType
from maintenance import backup, verification
from maintenance.config import ServiceSettings
from maintenance.providers.connections import PostgresConnections
from maintenance.providers.render import PostgresDetails
from maintenance.providers.service import ServiceError


@pytest.fixture
def restore_args(tmp_path):
    source = create_engine("sqlite://")
    try:
        initialize_database(source)
        with Session(source) as session, session.begin():
            # Az API név szerint, a mentés azonosító szerint rendez.
            session.add(Subject(id=7, name="Algebra"))
            session.add(Task(
                id=9, subject=Subject(id=4, name="Analízis"), title="ZH",
                task_type=TaskType.EXAM, deadline=date(2027, 1, 5), remaining_hours=Decimal("2.50"),
            ))
        path = backup.create_backup(source, "dpg-source", tmp_path)
    finally:
        source.dispose()

    settings = ServiceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-source",
        render_service_id="srv-test", render_backend_url="https://test.onrender.com",
    )
    target = PostgresDetails.model_validate({
        "id": "dpg-new", "name": "planner", "databaseName": "planner", "status": "available",
        "plan": "free", "region": "frankfurt", "version": "17", "owner": {"id": "tea-test"},
    })
    connections = PostgresConnections(
        external_url=SecretStr("postgresql://test:fake@dpg-new.frankfurt-postgres.render.com/planner"),
        internal_url=SecretStr("postgresql://test:fake@dpg-new/planner"),
    )
    return settings, target, connections, path


def test_restore_uses_external_url_and_never_overwrites_data(restore_args, tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    factory = Mock(return_value=engine)
    monkeypatch.setattr(backup, "create_engine", factory)
    try:
        backup.restore_render(*restore_args)
        url = factory.call_args.args[0]
        assert url.host == "dpg-new.frankfurt-postgres.render.com"
        assert url.drivername == "postgresql+psycopg" and url.query["sslmode"] == "require"
        assert factory.call_args.kwargs["hide_parameters"] is True
        with pytest.raises(backup.BackupError, match="már vannak adatok"):
            backup.restore_render(*restore_args)
        with Session(engine) as session:
            task = session.scalars(select(Task)).one()
            assert (task.id, task.subject_id, task.subject.name) == (9, 4, "Analízis")
            assert task.remaining_hours == Decimal("2.50")
    finally:
        engine.dispose()


@pytest.mark.parametrize("case", ["corrupt", "wrong_source", "same_target", "wrong_url", "creating"])
def test_reject_unsafe_restore_before_connecting(restore_args, case, monkeypatch):
    settings, target, connections, path = restore_args
    factory = Mock()
    monkeypatch.setattr(backup, "create_engine", factory)
    if case == "corrupt":
        path.write_bytes(b"{}")
    elif case == "wrong_source":
        settings.render_postgres_id = "dpg-other"
    elif case == "same_target":
        target.id = settings.render_postgres_id
    elif case == "wrong_url":
        connections = connections.model_copy(update={
            "external_url": SecretStr("postgresql://test:fake@dpg-source.frankfurt-postgres.render.com/planner")
        })
    else:
        target.status = "creating"

    with pytest.raises(backup.BackupError):
        backup.restore_render(settings, target, connections, path)
    factory.assert_not_called()


def test_restore_closes_engine_and_hides_driver_error(restore_args, monkeypatch):
    engine = Mock()
    monkeypatch.setattr(backup, "create_engine", Mock(return_value=engine))
    error = OperationalError("private-data", {}, Exception("fake-password"))
    monkeypatch.setattr(backup, "restore_backup", Mock(side_effect=error))
    with pytest.raises(backup.BackupError) as caught:
        backup.restore_render(*restore_args)
    assert "private-data" not in str(caught.value) and "fake-password" not in str(caught.value)
    engine.dispose.assert_called_once()


@pytest.fixture
def restored_database(restore_args, tmp_path, monkeypatch):
    """A valódi API és a próbaírás is ugyanazt az elkülönített céladatbázist használja."""
    engine = create_engine(f"sqlite:///{tmp_path / 'restored.db'}")
    monkeypatch.setattr(verification, "render_engine", lambda url: engine)
    monkeypatch.setenv("MAINTENANCE_MODE", "true")
    monkeypatch.setattr(engine, "url", engine.url.set(host="dpg-new", database="planner"))

    def session_override():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_session, session_override)
    try:
        backup.restore_backup(engine, backup.load_backup(restore_args[-1]))
        yield engine
    finally:
        engine.dispose()


def test_verify_switch_rolls_back_both_inserts_and_keeps_writes_blocked(
    restore_args, restored_database, monkeypatch,
):
    probe = Mock(wraps=backup.probe_write)
    monkeypatch.setattr(verification, "probe_write", probe)

    async def verify():
        transport = httpx.ASGITransport(app=app)
        await verification.verify_switch(*restore_args, transport=transport)
        async with httpx.AsyncClient(transport=transport, base_url="https://test.onrender.com") as client:
            response = await client.post("/subjects", json={"name": "Tiltott mentés"})
            assert response.status_code == 503

    asyncio.run(verify())
    probe.assert_called_once()
    saved = backup.load_backup(restore_args[-1])
    with Session(restored_database) as session:
        assert backup.read_contents(session, saved.planning) == saved.contents


@pytest.mark.parametrize("case", ["changed_task", "changed_subject", "wrong_database", "unlocked"])
def test_failed_api_check_prevents_probe(restore_args, restored_database, monkeypatch, case):
    if case == "wrong_database":
        monkeypatch.setattr(restored_database, "url", restored_database.url.set(host="dpg-other"))
    elif case == "unlocked":
        monkeypatch.setenv("MAINTENANCE_MODE", "false")
    else:
        with Session(restored_database) as session, session.begin():
            if case == "changed_task":
                session.get(Task, 9).subject_id = 7
            else:
                session.get(Subject, 4).name = "Másik név"

    probe = Mock()
    monkeypatch.setattr(verification, "probe_write", probe)
    with pytest.raises(ServiceError):
        asyncio.run(verification.verify_switch(*restore_args, transport=httpx.ASGITransport(app=app)))
    probe.assert_not_called()


def test_failed_probe_hides_database_error(restore_args, restored_database, monkeypatch):
    error = OperationalError("private-data", {}, Exception("fake-password"))
    monkeypatch.setattr(verification, "probe_write", Mock(side_effect=error))
    with pytest.raises(backup.BackupError, match="próbaírása") as caught:
        asyncio.run(verification.verify_switch(*restore_args, transport=httpx.ASGITransport(app=app)))
    assert "private-data" not in str(caught.value) and "fake-password" not in str(caught.value)
