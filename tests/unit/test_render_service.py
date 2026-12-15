"""Karbantartási mód hálózat és valódi Render-beállítások nélkül."""

import asyncio
from functools import partial
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from backend.database import database_fingerprint
from maintenance.config import ServiceSettings
from maintenance.providers.connections import ConnectionInfoError, PostgresConnections
from maintenance.providers.render import PostgresDetails
from maintenance.providers.service import ServiceError, maintenance_mode, switch_database

URL = "https://test.onrender.com"
SERVICE = "/v1/services/srv-test"
INFO = {
    "id": "srv-test", "type": "web_service", "autoDeployTrigger": "off",
    "ownerId": "tea-test", "serviceDetails": {"url": URL, "region": "frankfurt"},
}


def health(mode, host=None, component="backend"):
    headers = {} if mode is None else {"X-Maintenance-Mode": mode}
    if host:
        headers["X-Database-Fingerprint"] = database_fingerprint(host, "planner")
    return httpx.Response(200, headers=headers, json={"status": "ok", "component": component})


def run_operation(operation, args, responses):
    settings = ServiceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-test",
        render_service_id="srv-test", render_backend_url=URL + "/",
    )
    replies = iter(responses)
    calls = []

    def respond(request):
        if request.url.host == "api.render.com":
            assert request.headers["Authorization"] == "Bearer test-key"
        else:
            assert str(request.url) in (URL + "/health", URL + "/health/db")
            assert "Authorization" not in request.headers
        body = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, body))
        return next(replies)

    result = asyncio.run(operation(settings, *args, transport=httpx.MockTransport(respond)))
    return result, calls


def run(action, *responses):
    return run_operation(maintenance_mode, (action,), responses)


@pytest.mark.parametrize(("action", "mode"), [("status", "false"), ("on", "true"), ("off", "false")])
def test_read_only_when_no_change_needed(action, mode):
    result, calls = run(action, httpx.Response(200, json=INFO), health(mode))
    assert result == (mode == "true")
    assert calls == [("GET", SERVICE, None), ("GET", "/health", None)]


@pytest.mark.parametrize(("action", "before", "after"), [("on", "false", "true"), ("off", "true", "false")])
def test_switch_waits_for_deploy_and_checks_backend(monkeypatch, action, before, after):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    result, calls = run(
        action, httpx.Response(200, json=INFO), health(before), httpx.Response(200),
        httpx.Response(201, json={"id": "dep-test"}),
        httpx.Response(200, json={"id": "dep-test", "status": "update_in_progress"}),
        httpx.Response(200, json={"id": "dep-test", "status": "live"}), health(after),
    )
    assert result == (action == "on")
    assert calls[2:] == [
        ("PUT", SERVICE + "/env-vars/MAINTENANCE_MODE", {"value": after}),
        ("POST", SERVICE + "/deploys", {"deployMode": "deploy_only"}),
        ("GET", SERVICE + "/deploys/dep-test", None),
        ("GET", SERVICE + "/deploys/dep-test", None),
        ("GET", "/health", None),
    ]


def test_refuse_wrong_service_or_missing_flag():
    with pytest.raises(ServiceError, match="azonosítója"):
        run("on", httpx.Response(200, json={**INFO, "id": "srv-other"}))
    with pytest.raises(ServiceError, match="állapotjelzés"):
        run("on", httpx.Response(200, json=INFO), health(None))
    with pytest.raises(ServiceError, match="Auto-Deploy"):
        run("on", httpx.Response(200, json={**INFO, "autoDeployTrigger": "commit"}), health("false"))


def test_ambiguous_deploy_is_not_repeated():
    with pytest.raises(ServiceError, match="azonosítót"):
        run("on", httpx.Response(200, json=INFO), health("false"), httpx.Response(200),
            httpx.Response(202))


@pytest.mark.parametrize("status", ["update_failed", "live"])
def test_failed_deploy_or_unchanged_backend_is_not_success(status):
    with pytest.raises(ServiceError, match="sikertelen|nem a kért"):
        run(
            "on", httpx.Response(200, json=INFO), health("false"), httpx.Response(200),
            httpx.Response(201, json={"id": "dep-test"}),
            httpx.Response(200, json={"id": "dep-test", "status": status}), health("false"),
        )


def switch(*responses, host="dpg-new"):
    target = PostgresDetails.model_validate({
        "id": "dpg-new", "name": "planner", "databaseName": "planner", "status": "available",
        "plan": "free", "region": "frankfurt", "version": "17", "owner": {"id": "tea-test"},
    })
    connections = PostgresConnections(
        internal_url=SecretStr(f"postgresql://test:fake-pass@{host}/planner"),
        external_url=SecretStr("external-url-must-not-be-used"),
    )
    operation = partial(switch_database, source_database_name="planner")
    _, calls = run_operation(operation, (target, connections), responses)
    return calls


def deploy_responses():
    return [
        httpx.Response(200, json=INFO), health("true", "dpg-test"),
        httpx.Response(200), httpx.Response(201, json={"id": "dep-new"}),
        httpx.Response(200, json={"id": "dep-new", "status": "live"}),
    ]


def test_switch_only_updates_database_url_and_verifies_connection(caplog):
    calls = switch(*deploy_responses(), health("true", "dpg-new", "database"))
    assert calls == [
        ("GET", SERVICE, None),
        ("GET", "/health", None),
        ("PUT", SERVICE + "/env-vars/DATABASE_URL",
         {"value": "postgresql+psycopg://test:fake-pass@dpg-new/planner?sslmode=require"}),
        ("POST", SERVICE + "/deploys", {"deployMode": "deploy_only"}),
        ("GET", SERVICE + "/deploys/dep-new", None),
        ("GET", "/health/db", None),
    ]
    assert "fake-pass" not in caplog.text


def test_switch_already_done_only_verifies():
    calls = switch(httpx.Response(200, json=INFO), health("true", "dpg-new"),
                   health("true", "dpg-new", "database"))
    assert [method for method, _, _ in calls] == ["GET", "GET", "GET"]


def test_switch_stops_before_updating_wrong_service_or_database():
    with pytest.raises(ConnectionInfoError):
        switch(host="dpg-test")
    with pytest.raises(ServiceError, match="munkaterülete"):
        switch(httpx.Response(200, json={**INFO, "ownerId": "tea-other"}))
    with pytest.raises(ServiceError, match="írástiltás"):
        switch(httpx.Response(200, json=INFO), health("false"))
    with pytest.raises(ServiceError, match="azonosítható"):
        switch(httpx.Response(200, json=INFO), health("true", "dpg-other"))


@pytest.mark.parametrize(("mode", "host"), [("true", "dpg-test"), ("false", "dpg-new"), ("true", None)])
def test_live_deploy_requires_verified_target_and_maintenance(mode, host):
    with pytest.raises(ServiceError, match="nem igazolható"):
        switch(*deploy_responses(), health(mode, host, "database"))
