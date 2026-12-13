"""A karbantartó Render-lekérdezése fiktív beállításokkal és HTTP-válaszokkal."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
from pydantic import SecretStr
import pytest

from maintenance.config import MaintenanceSettings
from maintenance.providers.render import get_postgres_status


def query(handler):
    """A valódi konfigurációs fájlt és a hálózatot is kihagyjuk."""
    settings = MaintenanceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-test"
    )
    return asyncio.run(get_postgres_status(settings, transport=httpx.MockTransport(handler)))


def test_status_after_temporary_failure(monkeypatch):
    """Átmeneti hiba után ugyanazt a példányt kérdezzük le újra."""
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    calls = []

    def respond(request):
        assert request.method == "GET"
        assert str(request.url) == "https://api.render.com/v1/postgres/dpg-test"
        assert request.headers["Authorization"] == "Bearer test-key"
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(503)
        data = {
            "id": "dpg-test",
            "status": "available",
            "expiresAt": "2027-01-03T11:00:00+01:00",
        }
        return httpx.Response(200, json=data)

    database = query(respond)
    assert len(calls) == 2
    assert database.status == "available"
    assert database.expires_at == datetime(2027, 1, 3, 10, tzinfo=UTC)


@pytest.mark.parametrize(("code", "attempts"), [(401, 1), (403, 1), (429, 3), (503, 3)])
def test_retry_limit(monkeypatch, code, attempts):
    """Jogosultsági hibánál azonnal, átmeneti hibánál három próbálkozás után leállunk."""
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    respond = AsyncMock(side_effect=lambda request: httpx.Response(code))
    with pytest.raises(httpx.HTTPStatusError):
        query(respond)
    assert respond.await_count == attempts


def test_optional_expiry_and_database_identity():
    """A lejárat hiányozhat, az azonosítónak viszont egyeznie kell."""
    data = {"id": "dpg-test", "status": "available"}
    assert query(lambda request: httpx.Response(200, json=data)).expires_at is None
    data["id"] = "dpg-other"
    with pytest.raises(ValueError):
        query(lambda request: httpx.Response(200, json=data))
