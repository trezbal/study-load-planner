"""A teljes csere helyi adatbázisokkal és szimulált Render-válaszokkal."""

import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
import json
import sys
from unittest.mock import AsyncMock, Mock, call

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.database import database_fingerprint
from backend.init_db import initialize_database
from backend.models.subject import Subject
from maintenance import __main__ as cli
from maintenance import backup, controller, local_restore, preflight, scheduler, state, verification
from maintenance.config import ServiceSettings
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
        self.new_database_name = "planner"
        self.writes = []
        self.interrupt = None
        self.bad_contents = False
        self.fail_path = None
        self.extra_free = False

    def respond(self, request):
        path = request.url.path
        if path == self.fail_path:
            return httpx.Response(403, json={"message": "private-response"})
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
                name = SOURCE["databaseName"] if self.active == SOURCE["id"] else self.new_database_name
                headers["X-Database-Fingerprint"] = database_fingerprint(self.active, name)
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
                self.database = {
                    **SOURCE, "id": "dpg-new", "name": json.loads(request.content)["name"],
                    "databaseName": self.new_database_name,
                }
                if self.interrupt == step:
                    raise httpx.ReadTimeout("Elveszett válasz")
                return httpx.Response(201, json=self.database)
            if path.endswith("/env-vars/MAINTENANCE_MODE"):
                self.locked = json.loads(request.content)["value"] == "true"
                if not self.locked:
                    assert read_state().active_id == "dpg-new"
                return httpx.Response(200)
            if path.endswith("/env-vars/DATABASE_URL"):
                assert self.locked and f"@dpg-new/{self.new_database_name}?" in json.loads(request.content)["value"]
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
        if path.endswith("/deploys"):
            return httpx.Response(200, json=[{"deploy": {"status": "live"}}])
        if path == "/v1/postgres":
            assert request.url.params["ownerId"] == "tea-test"
            rows = [{"postgres": self.database}]
            if self.extra_free:
                rows.append({"postgres": {**SOURCE, "id": "dpg-other"}})
            return httpx.Response(200, json=rows)
        if path.endswith("/connection-info"):
            database_id = self.database["id"]
            name = self.database["databaseName"]
            assert path == f"/v1/postgres/{database_id}/connection-info"
            return httpx.Response(200, json={
                "externalConnectionString": f"postgresql://test:fake@{database_id}.frankfurt.render.com/{name}",
                "internalConnectionString": f"postgresql://test:fake@{database_id}/{name}",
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
    monkeypatch.setattr(preflight, "_check_backup", lambda config: None)
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(scheduler, "LOCK_FILE", tmp_path / "state" / "scheduler.lock")
    monkeypatch.setattr(ServiceSettings, "model_validate", lambda data: settings)
    transport = httpx.MockTransport(render.respond)
    monkeypatch.setattr(scheduler, "run_swap", partial(controller.run_swap, transport=transport))
    monkeypatch.setattr(cli, "preflight", partial(preflight.preflight, transport=transport))
    monkeypatch.setattr(cli, "find_target", partial(cli.find_target, transport=transport))
    monkeypatch.setattr(scheduler, "get_postgres_status",
                        partial(scheduler.get_postgres_status, transport=transport))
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
        sleep.assert_awaited_with(90)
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
            settings, approved_source_id=approved,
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


APPROVAL = ["--approve-delete", "dpg-old", "--permissions-checked"]


def command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["maintenance", *args])
    return cli.main()


@pytest.mark.parametrize(("path", "hint"), [
    ("/v1/postgres/dpg-old", "Postgres instances → Read"),
    ("/v1/services/srv-test", "Web and private services → Read"),
    ("/v1/postgres", "Postgres instances → Read"),
    ("/v1/services/srv-test/deploys", "Deployment information → Read"),
    ("/health/db", "backend elutasította a /health/db"),
    ("/v1/postgres/dpg-old/connection-info", "Postgres credentials and connection details → Read"),
])
def test_preflight_reports_denied_step_without_private_data(scenario, monkeypatch, caplog, path, hint):
    _, render, _ = scenario
    render.fail_path = path
    assert command(monkeypatch, "--preflight") == 1
    assert "HTTP 403" in caplog.text and hint in caplog.text
    for private in ("test-key", "private-response", "dpg-old", "srv-test", "tea-test"):
        assert private not in caplog.text
    assert not render.writes and read_state() is None


def test_preflight_has_no_remote_writes_or_swap_state(scenario, monkeypatch, caplog):
    _, render, _ = scenario
    assert command(monkeypatch, "--preflight") == 0
    render.fail_path = "/v1/postgres/dpg-old/connection-info"
    assert command(monkeypatch, "--swap", *APPROVAL) == 1
    assert "403" in caplog.text and "private-response" not in caplog.text
    render.fail_path = None
    render.extra_free = True
    assert command(monkeypatch, "--swap", *APPROVAL) == 1
    assert not render.writes and read_state() is None


def test_scheduler_runs_once_and_tracks_the_new_database(scenario, monkeypatch):
    _, render, _ = scenario
    start = datetime(2026, 12, 14, 14, tzinfo=UTC)
    end = start + timedelta(seconds=20)
    clock = Mock()
    clock.now.side_effect = [start, start, end]
    monkeypatch.setattr(scheduler, "datetime", clock)
    assert command(monkeypatch, "--swap-at", "2026-12-14T15:00:20+01:00", *APPROVAL) == 0
    assert asyncio.sleep.await_args_list == [call(20), call(90)]
    assert read_state().active_id == render.active == "dpg-new"
    assert command(monkeypatch, "--swap", *APPROVAL) == 1
    assert command(monkeypatch, "--resume", *APPROVAL) == 0
    assert len(render.writes) == 8


def test_manual_swap_and_explicit_resume(scenario, monkeypatch):
    _, render, _ = scenario
    render.interrupt = Step.CREATING
    assert command(monkeypatch, "--swap", *APPROVAL) == 1
    assert read_state().step == Step.CREATING
    assert command(monkeypatch, "--maintenance", "off") == 1
    assert render.locked
    assert command(monkeypatch, "--resume", *APPROVAL) == 0
    assert read_state().step == Step.DONE
    assert len(render.writes) == 8


def test_check_target_only_reads_and_reports_field_names(scenario, monkeypatch, caplog):
    run, render, _ = scenario
    render.interrupt = Step.CREATING
    with pytest.raises(httpx.ReadTimeout):
        run()
    before = read_state()
    writes = render.writes.copy()
    assert command(monkeypatch, "--check-target") == 0
    render.database.update(databaseName="other_private_db", region="oregon")
    assert command(monkeypatch, "--check-target") == 1
    assert "databaseName, region" in caplog.text
    assert "other_private_db" not in caplog.text and "dpg-new" not in caplog.text
    assert read_state() == before and render.writes == writes


def test_resume_old_creating_state_with_render_database_suffix(scenario, monkeypatch, caplog):
    run, render, target = scenario
    render.new_database_name = "planner_k2a7"
    render.interrupt = Step.CREATING
    with pytest.raises(httpx.ReadTimeout):
        run()
    # A korábbi verzió még nem tárolta a cél tényleges belső nevét.
    path = state.STATE_DIR / "swap.json"
    old = json.loads(path.read_text())
    old.pop("target_database_name")
    path.write_text(json.dumps(old))
    initial = read_state()
    assert initial.step == Step.CREATING
    writes = render.writes.copy()
    assert command(monkeypatch, "--check-target") == 0
    assert read_state() == initial and render.writes == writes

    render.interrupt = Step.SWITCHING
    with pytest.raises(httpx.ReadTimeout):
        run(resume=True)
    assert read_state().target_database_name == "planner_k2a7"
    render.database["databaseName"] = "planner_other"
    with pytest.raises(StateError, match="databaseName"):
        run(resume=True)
    render.database["databaseName"] = "planner_k2a7"
    result = run(resume=True)
    assert result.step == Step.DONE and result.run_id == initial.run_id
    assert not render.locked and render.active == "dpg-new"
    assert sum(path == "/v1/postgres" for _, path, _ in render.writes) == 1
    assert sum(method == "DELETE" for method, _, _ in render.writes) == 1
    assert "planner_k2a7" not in caplog.text
    with Session(target) as session:
        assert session.scalars(select(Subject.name)).all() == ["Analízis"]


def test_unsafe_cli_inputs_stop_before_writes(scenario, monkeypatch):
    _, render, _ = scenario
    for args in (["--swap"], ["--resume", "--approve-delete", "dpg-old"],
                 ["--watch", *APPROVAL], ["--sw", *APPROVAL]):
        with pytest.raises(SystemExit) as error:
            command(monkeypatch, *args)
        assert error.value.code == 2
    for when in ("2020-01-01T12:00:00Z", "2099-12-10T12:00:00"):
        assert command(monkeypatch, "--swap-at", when, *APPROVAL) == 1
    assert not render.writes and read_state() is None


def test_backup_preflight_stops_before_connecting_if_docker_is_down(tmp_path, monkeypatch):
    directory = tmp_path / "backups"
    monkeypatch.setattr(backup, "BACKUP_DIR", directory)
    docker = Mock(side_effect=backup.BackupError("Docker nem érhető el"))
    monkeypatch.setattr(local_restore, "check_docker", docker)
    engine = Mock()
    monkeypatch.setattr(backup, "render_engine", engine)
    with pytest.raises(backup.BackupError, match="Docker"):
        preflight._check_backup(Mock())
    assert directory.is_dir() and not list(directory.iterdir())
    engine.assert_not_called()
