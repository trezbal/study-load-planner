"""A teljes csere helyi adatbázisokkal és szimulált Render-válaszokkal."""

import asyncio
from contextlib import contextmanager
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.database import database_fingerprint
from backend.init_db import initialize_database
from backend.models.subject import Subject
from maintenance import backup, controller, local_restore, state, verification
from maintenance.config import BackupSettings, ServiceSettings
from maintenance.providers.service import ServiceError
from maintenance.state import StateError, Step, read_state

SOURCE = {
    "id": "dpg-old", "name": "planner", "owner": {"id": "tea-test"},
    "databaseName": "planner", "region": "frankfurt", "plan": "free",
    "version": "17", "status": "available", "ipAllowList": [],
}


class FakeRender:
    """Egyetlen Free hely, a deploy után megváltozó backenddel."""

    def __init__(self):
        self.locked = False
        self.active = "dpg-old"
        self.database = SOURCE
        self.writes = []
        self.interrupt = None
        self.bad_contents = False

    def respond(self, request):
        path = request.url.path
        if request.url.host == "test.onrender.com":
            assert request.method == "GET" and "Authorization" not in request.headers
            if path == "/subjects":
                if self.bad_contents and self.active == "dpg-new":
                    return httpx.Response(200, json=[])
                return httpx.Response(200, json=[{"id": 1, "name": "Analízis"}])
            if path == "/tasks":
                return httpx.Response(200, json=[])
            component = {"/health": "backend", "/health/db": "database"}[path]
            if component == "database":
                assert self.database and self.active == self.database["id"]
            headers = {"X-Maintenance-Mode": str(self.locked).lower()}
            if self.locked:
                headers["X-Database-Fingerprint"] = database_fingerprint(self.active, "planner")
            return httpx.Response(200, json={"status": "ok", "component": component}, headers=headers)

        assert request.url.host == "api.render.com"
        assert request.headers["Authorization"] == "Bearer test-key"
        if request.method != "GET":
            step = read_state().step
            self.writes.append((request.method, path, step))
            if request.method == "DELETE":
                assert path == "/v1/postgres/dpg-old" and self.locked
                self.database = None
                return httpx.Response(204)
            if path == "/v1/postgres":
                assert self.database is None and self.locked
                self.database = {**SOURCE, "id": "dpg-new", "name": json.loads(request.content)["name"]}
                if self.interrupt == step:
                    raise httpx.ReadTimeout("Elveszett válasz")
                return httpx.Response(201, json=self.database)
            if path.endswith("/env-vars/MAINTENANCE_MODE"):
                self.locked = json.loads(request.content)["value"] == "true"
                if not self.locked:
                    assert read_state().active_id == "dpg-new"
                return httpx.Response(200)
            if path.endswith("/env-vars/DATABASE_URL"):
                assert self.locked and "@dpg-new/" in json.loads(request.content)["value"]
                self.active = "dpg-new"
                return httpx.Response(200)
            assert path == "/v1/services/srv-test/deploys"
            if self.interrupt == step:
                raise httpx.ReadTimeout("Elveszett válasz")
            return httpx.Response(201, json={"id": "dep-test"})

        if path == "/v1/services/srv-test":
            return httpx.Response(200, json={
                "id": "srv-test", "type": "web_service", "autoDeployTrigger": "off",
                "ownerId": "tea-test", "serviceDetails": {
                    "url": "https://test.onrender.com", "region": "frankfurt",
                    "healthCheckPath": "/health", "maxShutdownDelaySeconds": 30,
                },
            })
        if path.endswith("/deploys/dep-test"):
            return httpx.Response(200, json={"id": "dep-test", "status": "live"})
        if path == "/v1/postgres":
            return httpx.Response(200, json=[{"postgres": self.database}])
        if path == "/v1/postgres/dpg-new/connection-info":
            return httpx.Response(200, json={
                "externalConnectionString": "postgresql://test:fake@dpg-new.frankfurt.render.com/planner",
                "internalConnectionString": "postgresql://test:fake@dpg-new/planner",
            })
        if self.database is None:
            assert path == "/v1/postgres/dpg-old"
            return httpx.Response(404)
        assert path == "/v1/postgres/" + self.database["id"]
        return httpx.Response(200, json=self.database)


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    render = FakeRender()
    settings = ServiceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-old",
        render_service_id="srv-test", render_backend_url="https://test.onrender.com",
    )
    source = BackupSettings(
        _env_file=None, render_postgres_id="dpg-old",
        database_url=SecretStr("postgresql://test:fake@dpg-old.frankfurt.render.com/planner"),
    )
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    target = create_engine(f"sqlite:///{tmp_path / 'target.db'}")

    @contextmanager
    def temporary_database():
        engine = create_engine("sqlite://")
        try:
            yield engine
        finally:
            engine.dispose()

    def save(config):
        assert render.locked and read_state().step == Step.LOCKED
        sleep.assert_awaited_once_with(90)
        with temporary_database() as engine:
            initialize_database(engine)
            with Session(engine) as session, session.begin():
                session.add(Subject(id=1, name="Analízis"))
            return backup.create_backup(engine, config.render_postgres_id, tmp_path)

    monkeypatch.setattr(controller, "backup_render", save)
    monkeypatch.setattr(local_restore, "temporary_postgres", temporary_database)
    monkeypatch.setattr(backup, "render_engine", lambda url: target)
    monkeypatch.setattr(verification, "render_engine", lambda url: target)

    def run(resume=False, approved="dpg-old"):
        return asyncio.run(controller.run_swap(
            settings, approved_source_id=approved, backup_settings=source,
            resume=resume, transport=httpx.MockTransport(render.respond),
        ))

    try:
        yield run, render, target
    finally:
        target.dispose()


@pytest.mark.parametrize("interrupt", [None, Step.LOCKING, Step.CREATING, Step.SWITCHING, Step.UNLOCKING])
def test_full_swap_once_even_if_response_is_lost(scenario, interrupt):
    run, render, target = scenario
    if interrupt:
        render.interrupt = interrupt
        with pytest.raises(httpx.ReadTimeout):
            run()
        assert read_state().step == interrupt
    result = run(resume=interrupt is not None)
    assert result.step == Step.DONE
    assert result.active_id == render.active == "dpg-new"
    assert not render.locked
    assert run(resume=True) == result
    assert [(method, step) for method, _, step in render.writes] == [
        ("PUT", Step.LOCKING), ("POST", Step.LOCKING),
        ("DELETE", Step.DELETING), ("POST", Step.CREATING),
        ("PUT", Step.SWITCHING), ("POST", Step.SWITCHING),
        ("PUT", Step.UNLOCKING), ("POST", Step.UNLOCKING),
    ]
    with Session(target) as session:
        assert session.scalars(select(Subject.name)).all() == ["Analízis"]


def test_failed_verification_preserves_lock_and_backup(scenario):
    run, render, _ = scenario
    render.bad_contents = True
    with pytest.raises(ServiceError, match="eltér"):
        run()
    saved = read_state()
    assert saved.step == Step.SWITCHED and render.locked
    assert backup.load_backup(saved.backup_path).source_id == "dpg-old"
    with pytest.raises(StateError):
        run(resume=True, approved="dpg-other")
    render.bad_contents = False
    assert run(resume=True).run_id == saved.run_id
    assert read_state().step == Step.DONE


def test_restart_before_unlock_rechecks_data(scenario, monkeypatch):
    run, render, _ = scenario
    save = state._save

    def interrupt(progress):
        if progress.step == Step.UNLOCKING:
            raise OSError("Nincs hely az állapotfájlnak")
        save(progress)

    with monkeypatch.context() as patch:
        patch.setattr(state, "_save", interrupt)
        with pytest.raises(OSError):
            run()
    assert read_state().step == Step.VERIFIED and render.locked
    render.bad_contents = True
    with pytest.raises(ServiceError, match="eltér"):
        run(resume=True)
    assert read_state().step == Step.VERIFIED and render.locked
    render.bad_contents = False
    assert run(resume=True).step == Step.DONE


def test_wrong_approval_or_missing_run_cannot_start_swap(scenario):
    run, render, _ = scenario
    with pytest.raises(StateError):
        run(approved="dpg-other")
    with pytest.raises(StateError):
        run(resume=True)
    assert read_state() is None and not render.writes
