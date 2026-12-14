"""Az adatbázis létrehozását kizárólag helyettesített Render API-val próbáljuk."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from maintenance.config import MaintenanceSettings
from maintenance.providers.render import PostgresCreationError, PostgresDetails, create_postgres

SOURCE = {
    "id": "dpg-source", "status": "available", "name": "planner",
    "owner": {"id": "tea-test"}, "environmentId": "evm-test",
    "databaseName": "planner_db", "databaseUser": "old_user",
    "region": "frankfurt", "plan": "free", "version": "17",
    "ipAllowList": [{"cidrBlock": "192.0.2.0/24", "description": "Teszt"}],
}
TARGET = {**SOURCE, "id": "dpg-new", "status": "creating", "databaseUser": "new_user"}


def create(handler, source=SOURCE):
    settings = MaintenanceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-source"
    )
    return asyncio.run(create_postgres(
        settings, PostgresDetails.model_validate(source), transport=httpx.MockTransport(handler)
    ))


def test_create_free_database_uses_only_selected_settings():
    def respond(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.render.com/v1/postgres"
        assert request.headers["Authorization"] == "Bearer test-key"
        assert json.loads(request.content) == {
            "name": "planner", "databaseName": "planner_db", "ownerId": "tea-test",
            "environmentId": "evm-test", "plan": "free", "region": "frankfurt",
            "version": "17", "ipAllowList": SOURCE["ipAllowList"],
        }
        return httpx.Response(201, json=TARGET)

    database = create(respond)
    assert database.id == "dpg-new"
    assert database.status == "creating"


def test_empty_allow_list_stays_empty_without_environment():
    source = {**SOURCE, "ipAllowList": [], "environmentId": None}

    def respond(request):
        payload = json.loads(request.content)
        assert payload["ipAllowList"] == []
        assert "environmentId" not in payload
        return httpx.Response(201, json={**source, "id": "dpg-new"})

    assert create(respond, source).status == "available"


@pytest.mark.parametrize("change", [{"id": "dpg-other"}, {"plan": "pro"}, {"ipAllowList": None}])
def test_invalid_source_stops_before_post(change):
    respond = AsyncMock()
    with pytest.raises(PostgresCreationError):
        create(respond, {**SOURCE, **change})
    respond.assert_not_awaited()


@pytest.mark.parametrize("change", [{"id": "dpg-source"}, {"region": "oregon"}, {"owner": {}}])
def test_reject_unverified_target(change):
    with pytest.raises(PostgresCreationError):
        create(lambda request: httpx.Response(201, json={**TARGET, **change}))


def test_timeout_does_not_repeat_post():
    respond = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    with pytest.raises(httpx.ReadTimeout):
        create(respond)
    respond.assert_awaited_once()
