"""Karbantartási mód hálózat és valódi Render-beállítások nélkül."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from maintenance.config import ServiceSettings
from maintenance.providers.service import ServiceError, maintenance_mode

URL = "https://test.onrender.com"
SERVICE = "/v1/services/srv-test"
INFO = {
    "id": "srv-test", "type": "web_service", "autoDeployTrigger": "off",
    "serviceDetails": {"url": URL},
}


def health(mode):
    headers = {} if mode is None else {"X-Maintenance-Mode": mode}
    return httpx.Response(200, headers=headers, json={"status": "ok", "component": "backend"})


def run(action, *responses):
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
            assert str(request.url) == URL + "/health"
            assert "Authorization" not in request.headers
        body = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, body))
        return next(replies)

    result = asyncio.run(maintenance_mode(settings, action, transport=httpx.MockTransport(respond)))
    return result, calls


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
