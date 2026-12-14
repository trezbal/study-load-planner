"""A törlési lépés ellenőrzése fiktív HTTP-válaszokkal és helyi tesztadatokkal."""

import asyncio
from contextlib import contextmanager
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.database import database_fingerprint
from backend.init_db import initialize_database
from backend.models.subject import Subject
from maintenance import deletion, local_restore
from maintenance.backup import BackupError, create_backup
from maintenance.config import ServiceSettings
from maintenance.providers.render import PostgresDetails
from maintenance.providers.service import ServiceError

SOURCE = {
    "id": "dpg-source", "status": "available", "name": "planner",
    "owner": {"id": "tea-test"}, "databaseName": "planner_db",
    "region": "frankfurt", "plan": "free", "version": "17", "ipAllowList": [],
}
SERVICE = {
    "id": "srv-test", "type": "web_service", "autoDeployTrigger": "off", "ownerId": "tea-test",
    "serviceDetails": {
        "url": "https://test.onrender.com", "region": "frankfurt", "healthCheckPath": "/health",
    },
}
RESOURCE = "/v1/postgres/dpg-source"


def health(mode="true"):
    return httpx.Response(200, json={"status": "ok", "component": "database"}, headers={
        "X-Maintenance-Mode": mode,
        "X-Database-Fingerprint": database_fingerprint("dpg-source", "planner_db"),
    })


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    settings = ServiceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-source",
        render_service_id="srv-test", render_backend_url="https://test.onrender.com",
    )
    source = create_engine("sqlite://")
    try:
        initialize_database(source)
        with Session(source) as session, session.begin():
            session.add(Subject(id=1, name="Analízis"))
        path = create_backup(source, "dpg-source", tmp_path)
    finally:
        source.dispose()

    calls = []

    @contextmanager
    def temporary_database():
        target = create_engine("sqlite://")
        try:
            yield target
            calls.append("restore OK")
        finally:
            target.dispose()

    monkeypatch.setattr(local_restore, "temporary_postgres", temporary_database)
    replies = [
        health(), httpx.Response(200, json=SERVICE), httpx.Response(200, json=SOURCE),
        httpx.Response(200, json=[{"id": 1, "name": "Analízis"}]),
        httpx.Response(200, json=[]), health(),
    ]

    def respond(request):
        if request.url.host == "api.render.com":
            assert request.headers["Authorization"] == "Bearer test-key"
        else:
            assert request.url.host == "test.onrender.com"
            assert "Authorization" not in request.headers
        calls.append(f"{request.method} {request.url.path}")
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def run(approved="dpg-source"):
        asyncio.run(deletion.delete_source(
            settings, PostgresDetails.model_validate(SOURCE), path,
            approved_source_id=approved, transport=httpx.MockTransport(respond),
        ))

    return run, calls, replies, path


def test_delete_once_after_verified_restore_then_wait_for_absence(scenario, monkeypatch):
    run, calls, replies, _ = scenario
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    replies.extend([httpx.Response(204), httpx.Response(200, json=SOURCE), httpx.Response(404)])
    run()
    assert calls == [
        "GET /health/db", "restore OK", "GET /v1/services/srv-test", f"GET {RESOURCE}",
        "GET /subjects", "GET /tasks", "GET /health/db",
        f"DELETE {RESOURCE}", f"GET {RESOURCE}", f"GET {RESOURCE}",
    ]


def test_wrong_permission_or_corrupt_backup_stops_before_network(scenario):
    run, calls, _, path = scenario
    with pytest.raises(deletion.DeletionError):
        run(approved="dpg-other")
    path.write_bytes(b"{}")
    with pytest.raises(BackupError):
        run()
    assert calls == []


def test_failed_restore_prevents_delete(scenario, monkeypatch):
    run, calls, _, _ = scenario

    def fail_probe(*args):
        raise BackupError("Sikertelen próbaírás")

    monkeypatch.setattr(local_restore, "probe_write", fail_probe)
    with pytest.raises(BackupError):
        run()
    assert calls == ["GET /health/db"]


@pytest.mark.parametrize(("index", "reply"), [
    (0, health("false")),
    (1, httpx.Response(200, json={**SERVICE, "ownerId": "tea-other"})),
    (1, httpx.Response(200, json={
        **SERVICE, "serviceDetails": {**SERVICE["serviceDetails"], "healthCheckPath": "/health/db"},
    })),
    (2, httpx.Response(200, json={**SOURCE, "id": "dpg-other"})),
    (3, httpx.Response(200, json=[{"id": 1, "name": "Új név"}])),
    (5, health("false")),
])
def test_changed_source_or_unlocked_backend_stops_delete(scenario, index, reply):
    run, calls, replies, _ = scenario
    replies[index] = reply
    with pytest.raises((deletion.DeletionError, ServiceError)):
        run()
    assert f"DELETE {RESOURCE}" not in calls


@pytest.mark.parametrize("responses", [
    [httpx.ReadTimeout("timeout")],
    [httpx.Response(404)],
    [httpx.Response(204), httpx.Response(403)],
])
def test_uncertain_result_never_repeats_delete(scenario, responses):
    run, calls, replies, _ = scenario
    replies.extend(responses)
    with pytest.raises(deletion.DeletionError):
        run()
    assert calls.count(f"DELETE {RESOURCE}") == 1


def test_still_visible_at_deadline_is_not_success(scenario, monkeypatch):
    run, calls, replies, _ = scenario
    monkeypatch.setattr(deletion, "DELETE_TIMEOUT_SECONDS", 0)
    replies.extend([httpx.Response(204), httpx.Response(200, json=SOURCE)])
    with pytest.raises(deletion.DeletionError, match="bizonytalan"):
        run()
    assert calls[-2:] == [f"DELETE {RESOURCE}", f"GET {RESOURCE}"]
