"""Az időzítés ellenőrzése hálózat, titkok és valódi várakozás nélkül."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, call

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from maintenance import scheduler
from maintenance.config import MaintenanceSettings, ServiceSettings
from maintenance.providers.render import PostgresStatus
from maintenance.state import StateError


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Minden teszt külön zárolási fájlt kap."""
    monkeypatch.setattr(scheduler, "LOCK_FILE", tmp_path / "state" / "scheduler.lock")
    return MaintenanceSettings(
        _env_file=None,
        render_api_key=SecretStr("test-key"),
        render_postgres_id="dpg-test",
        check_interval_seconds=15,
    )


def test_watch_recovers_from_network_error(settings, monkeypatch):
    """Az első ellenőrzés hibája után a következő ütemben újra próbálkozunk."""
    check = AsyncMock(side_effect=[httpx.ReadTimeout("timeout"), None])
    sleep = AsyncMock(side_effect=[None, asyncio.CancelledError()])
    monkeypatch.setattr(scheduler, "check_once", check)
    monkeypatch.setattr(asyncio, "sleep", sleep)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(scheduler.watch(settings))

    assert check.await_args_list == [call(settings), call(settings)]
    assert sleep.await_args_list == [call(15), call(15)]


def test_only_one_watcher_and_restart_after_stop(settings, monkeypatch):
    """A második ütemező nem indulhat el, de leállítás után újraindítható."""
    async def check(config):
        with pytest.raises(BlockingIOError):
            await scheduler.watch(config)
        raise asyncio.CancelledError

    monkeypatch.setattr(scheduler, "check_once", check)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(scheduler.watch(settings))


@pytest.mark.parametrize("seconds", [0, -1])
def test_check_interval_must_be_positive(seconds):
    with pytest.raises(ValidationError) as error:
        MaintenanceSettings(
            _env_file=None,
            render_api_key=SecretStr("test-key"),
            render_postgres_id="dpg-test",
            check_interval_seconds=seconds,
        )
    assert error.value.errors()[0]["loc"] == ("check_interval_seconds",)


@pytest.mark.parametrize("reason", ["unavailable", "expires", "network"])
def test_scheduled_swap_cannot_start_after_failed_check(settings, monkeypatch, reason):
    service = ServiceSettings(
        _env_file=None, **settings.model_dump(), render_service_id="srv-test",
        render_backend_url="https://test.onrender.com",
    )
    when = datetime.now(UTC) + timedelta(hours=1)
    check = AsyncMock(return_value=PostgresStatus(
        id="dpg-test", status="unavailable" if reason == "unavailable" else "available",
        expiresAt=when if reason == "expires" else None,
    ))
    if reason == "network":
        check.side_effect = httpx.ReadTimeout("timeout")
    swap = AsyncMock()
    monkeypatch.setattr(scheduler, "read_state", lambda: None)
    monkeypatch.setattr(scheduler, "check_once", check)
    monkeypatch.setattr(scheduler, "run_swap", swap)
    with pytest.raises(httpx.ReadTimeout if reason == "network" else StateError):
        asyncio.run(scheduler.execute_swap(service, "dpg-test", when=when))
    swap.assert_not_awaited()
