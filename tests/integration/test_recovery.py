"""Megszakított cserék újranyitása helyi tesztadatokkal, élő Render-hívás nélkül."""

import asyncio
from hashlib import sha256
import json

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.database import database_fingerprint
from backend.init_db import initialize_database
from backend.models.subject import Subject
from maintenance import backup, recovery, state
from maintenance.config import ServiceSettings
from maintenance.providers.connections import PostgresConnections
from maintenance.providers.render import PostgresDetails
from maintenance.providers.service import ServiceError
from maintenance.state import StateError, Step, open_run, read_state


@pytest.fixture
def setup_run(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    settings = ServiceSettings(
        _env_file=None, render_api_key=SecretStr("private-test-key"), render_postgres_id="dpg-old",
        render_service_id="srv-test", render_backend_url="https://test.onrender.com",
    )
    source = PostgresDetails.model_validate({
        "id": "dpg-old", "name": "planner", "owner": {"id": "tea-test"},
        "region": "frankfurt", "plan": "free", "version": "17", "status": "available",
        "databaseName": "planner", "ipAllowList": [{"cidrBlock": "192.0.2.1/32", "description": ""}],
        "databaseUser": "ignored-user", "password": "ignored-password",
    })
    engine = create_engine("sqlite://")
    try:
        initialize_database(engine)
        with Session(engine) as session, session.begin():
            session.add(Subject(id=1, name="Analízis"))
        path = backup.create_backup(engine, source.id, tmp_path)
    finally:
        engine.dispose()
    with open_run(settings, source) as run:
        run.advance(Step.LOCKING)
        run.advance(Step.LOCKED)
        run.advance(Step.BACKED_UP, backup_path=path)
    return settings, source, path


def test_reopen_checks_lock_identity_and_secret_exclusion(setup_run):
    settings, source, path = setup_run
    with open_run(settings) as run:
        assert run.state.source == source
        assert run.state.backup_path == path.resolve()
        assert run.state.step == Step.BACKED_UP
        with pytest.raises(StateError, match="Már fut"), open_run(settings):
            pass
        with pytest.raises(StateError, match="ugorható"):
            run.advance(Step.CREATED)
    with pytest.raises(StateError, match="zárolása"):
        run.advance(Step.DELETING)
    with pytest.raises(StateError, match="Befejezetlen"), open_run(settings, source):
        pass
    settings.render_service_id = "srv-other"
    with pytest.raises(StateError, match="eltér"), open_run(settings):
        pass
    raw = (state.STATE_DIR / "swap.json").read_text()
    for private in ("private-test-key", "ignored-user", "ignored-password", "Analízis"):
        assert private not in raw


def test_replaced_backup_with_matching_new_checksum_still_fails(setup_run):
    settings, _, path = setup_run
    changed = path.read_bytes() + b" "
    path.write_bytes(changed)
    path.with_suffix(".sha256").write_text(sha256(changed).hexdigest())
    with pytest.raises(StateError, match="megváltozott"), open_run(settings):
        pass


def test_failed_save_keeps_last_checkpoint(setup_run, monkeypatch):
    settings, _, _ = setup_run
    def interrupt(*args):
        raise OSError("disk full")
    with open_run(settings) as run:
        monkeypatch.setattr(state.os, "replace", interrupt)
        with pytest.raises(OSError):
            run.advance(Step.DELETING)
        assert read_state() == run.state
        assert run.state.step == Step.BACKED_UP


def service_response(settings):
    return httpx.Response(200, json={
        "id": "srv-test", "type": "web_service", "autoDeployTrigger": "off",
        "ownerId": "tea-test", "serviceDetails": {
            "url": settings.render_backend_url, "region": "frankfurt",
        },
    })


def test_interrupted_deletion_only_reads_render(setup_run, monkeypatch):
    settings, source, _ = setup_run

    async def interrupted(*args, before_delete, **kwargs):
        before_delete()
        assert read_state().step == Step.DELETING
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(recovery, "delete_source", interrupted)
    with open_run(settings) as run, pytest.raises(httpx.ReadTimeout):
        asyncio.run(recovery.delete_or_check(run, approved_source_id=source.id))

    def respond(request):
        assert request.method == "GET"
        if request.url.path == "/v1/services/srv-test":
            return service_response(settings)
        assert request.url.path == "/v1/postgres/dpg-old"
        return httpx.Response(404)

    with open_run(settings) as run:
        asyncio.run(recovery.delete_or_check(
            run, approved_source_id=source.id, transport=httpx.MockTransport(respond)
        ))
        assert read_state().step == Step.DELETED


def test_lost_create_response_is_reconciled_without_another_post(setup_run):
    settings, _, _ = setup_run
    with open_run(settings) as run:
        run.advance(Step.DELETING)
        run.advance(Step.DELETED)
        name = run.state.target_name

        def timeout(request):
            assert request.method == "POST"
            assert read_state().step == Step.CREATING
            assert json.loads(request.content)["name"] == name
            raise httpx.ReadTimeout("timeout")

        with pytest.raises(httpx.ReadTimeout):
            asyncio.run(recovery.create_or_find(run, transport=httpx.MockTransport(timeout)))

    target = {"postgres": {
        "id": "dpg-new", "name": name, "owner": {"id": "tea-test"}, "databaseName": "planner",
        "region": "frankfurt", "plan": "free", "version": "17", "status": "creating",
        "ipAllowList": [{"cidrBlock": "192.0.2.1/32", "description": ""}],
    }}
    for matches in ([], [target, target], [target]):
        def find(request):
            assert request.method == "GET"
            assert request.url.params["name"] == name
            assert request.url.params["ownerId"] == "tea-test"
            return httpx.Response(200, json=matches)

        with open_run(settings) as run:
            if len(matches) != 1:
                with pytest.raises(StateError):
                    asyncio.run(recovery.create_or_find(run, transport=httpx.MockTransport(find)))
                assert read_state().step == Step.CREATING
            else:
                asyncio.run(recovery.create_or_find(run, transport=httpx.MockTransport(find)))
                assert read_state().target_id == "dpg-new"
                assert read_state().step == Step.CREATED


@pytest.fixture
def restoring(setup_run):
    settings, source, _ = setup_run
    with open_run(settings) as run:
        run.advance(Step.DELETING)
        run.advance(Step.DELETED)
        run.advance(Step.CREATING)
        run.advance(Step.CREATED, target_id="dpg-new")
        run.advance(Step.READY)
        run.advance(Step.RESTORING)
        target = source.model_copy(update={"id": "dpg-new", "name": run.state.target_name})
    connections = PostgresConnections(
        external_url=SecretStr("postgresql://test:fake@dpg-new.frankfurt-postgres.render.com/planner"),
        internal_url=SecretStr("postgresql://test:fake@dpg-new/planner"),
    )
    return target, connections


def test_committed_restore_is_not_duplicated_after_restart(setup_run, restoring, tmp_path, monkeypatch):
    settings, _, path = setup_run
    target, connections = restoring
    engine = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    monkeypatch.setattr(backup, "render_engine", lambda url: engine)
    try:
        backup.restore_render(settings, target, connections, path)
        with open_run(settings) as run:
            asyncio.run(recovery.restore_or_check(run, target, connections))
            assert read_state().step == Step.RESTORED
        with Session(engine) as session:
            assert session.scalars(select(Subject.name)).all() == ["Analízis"]
    finally:
        engine.dispose()


def test_interrupted_switch_never_redeploys(setup_run, restoring):
    settings, source, _ = setup_run
    target, connections = restoring
    with open_run(settings) as run:
        run.advance(Step.RESTORED)
        run.advance(Step.SWITCHING)

    active = source.id

    def respond(request):
        assert request.method == "GET"
        if request.url.path == "/v1/services/srv-test":
            return service_response(settings)
        component = {"/health": "backend", "/health/db": "database"}[request.url.path]
        return httpx.Response(200, json={"status": "ok", "component": component}, headers={
            "X-Maintenance-Mode": "true",
            "X-Database-Fingerprint": database_fingerprint(active, "planner"),
        })

    transport = httpx.MockTransport(respond)
    with open_run(settings) as run, pytest.raises(ServiceError, match="régi beállítás"):
        asyncio.run(recovery.switch_or_check(run, target, connections, transport=transport))
    assert read_state().step == Step.SWITCHING

    active = target.id
    with open_run(settings) as run:
        asyncio.run(recovery.switch_or_check(run, target, connections, transport=transport))
        assert read_state().step == Step.SWITCHED
        run.advance(Step.VERIFIED)
        assert read_state().active_id == target.id
    settings.render_postgres_id = target.id
    with open_run(settings) as run:
        run.advance(Step.UNLOCKING)
        run.advance(Step.DONE)
    with pytest.raises(StateError, match="lecserélt"), open_run(settings, source):
        pass
