"""Az adatbázis létrehozását kizárólag helyettesített Render API-val próbáljuk."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock, call

import httpx
import pytest
from pydantic import SecretStr

from maintenance.config import MaintenanceSettings
from maintenance.providers import render
from maintenance.providers.render import (
    PostgresCreationError, PostgresDetails, create_postgres, wait_for_postgres,
)
from maintenance.recovery import create_or_find
from maintenance.state import Step, SwapRun

SOURCE = {
    "id": "dpg-source", "status": "available", "name": "planner",
    "owner": {"id": "tea-test"}, "environmentId": "evm-test",
    "databaseName": "planner_db", "databaseUser": "old_user",
    "region": "frankfurt", "plan": "free", "version": "17",
    "ipAllowList": [{"cidrBlock": "192.0.2.0/24", "description": "Teszt"}],
}
TARGET = {**SOURCE, "id": "dpg-new", "status": "creating", "databaseUser": "new_user"}


def render_settings():
    return MaintenanceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-source"
    )


def create(handler, source=SOURCE):
    return asyncio.run(create_postgres(
        render_settings(), PostgresDetails.model_validate(source),
        transport=httpx.MockTransport(handler),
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


def test_render_can_append_a_suffix_to_the_requested_database_name():
    actual = {**TARGET, "databaseName": "planner_db_6a2z"}
    assert create(lambda request: httpx.Response(201, json=actual)).database_name == "planner_db_6a2z"


@pytest.mark.parametrize("change", [
    {"databaseName": "other_db_6a2z"}, {"databaseName": "planner_db_6a2z/other"},
    {"databaseName": "planner_db_6a2z", "name": "other"},
    {"databaseName": "planner_db_6a2z", "owner": {"id": "tea-other"}},
    {"databaseName": "planner_db_6a2z", "ipAllowList": []},
])
def test_suffix_does_not_allow_other_changes(change):
    with pytest.raises(PostgresCreationError):
        create(lambda request: httpx.Response(201, json={**TARGET, **change}))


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


def test_resume_interrupted_creation_finds_existing_database_without_post():
    """Az előző létrehozási kérés válasza elveszett, de a Render már létrehozta a célt."""
    run = Mock(spec=SwapRun, settings=render_settings())
    run.state = Mock(
        step=Step.CREATING, source=PostgresDetails.model_validate(SOURCE),
        target_id=None, target_name="planner-test", target_db_name="planner_db",
    )
    target = {**TARGET, "name": "planner-test", "databaseName": "planner_db_6a2z"}
    methods = []

    def respond(request):
        methods.append(request.method)
        assert request.url.path == "/v1/postgres"
        assert request.url.params["ownerId"] == "tea-test"
        assert request.url.params["name"] == "planner-test"
        return httpx.Response(200, json=[{"postgres": target}])

    asyncio.run(create_or_find(run, transport=httpx.MockTransport(respond)))

    assert methods == ["GET"]
    run.advance.assert_called_once_with(
        Step.CREATED, target_id="dpg-new", target_database_name="planner_db_6a2z",
    )


def test_wait_polls_only_new_database_and_retries_temporary_error(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    replies = iter([
        httpx.Response(503),
        httpx.Response(200, json=TARGET),
        httpx.Response(200, json={**TARGET, "status": "available"}),
    ])

    def respond(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/postgres/dpg-new"
        return next(replies)

    created = create(lambda request: httpx.Response(201, json=TARGET))
    ready = asyncio.run(wait_for_postgres(
        render_settings(), created, transport=httpx.MockTransport(respond)
    ))
    assert ready.id == created.id and ready.status == "available"
    assert sleep.await_args_list == [call(1), call(5)]


def test_wait_refuses_source_before_request():
    respond = AsyncMock()
    with pytest.raises(PostgresCreationError, match="forráspéldány"):
        asyncio.run(wait_for_postgres(
            render_settings(), PostgresDetails.model_validate(SOURCE),
            transport=httpx.MockTransport(respond),
        ))
    respond.assert_not_awaited()


@pytest.mark.parametrize(("change", "error"), [
    ({"id": "dpg-source"}, ValueError),
    ({"region": "oregon"}, PostgresCreationError),
    ({"status": "suspended"}, PostgresCreationError),
])
def test_wait_rejects_wrong_target_or_unexpected_state(change, error):
    data = {**TARGET, "status": "available", **change}
    respond = AsyncMock(return_value=httpx.Response(200, json=data))
    with pytest.raises(error):
        asyncio.run(wait_for_postgres(
            render_settings(), PostgresDetails.model_validate(TARGET),
            transport=httpx.MockTransport(respond),
        ))
    respond.assert_awaited_once()


def test_wait_has_deadline_even_while_creating(monkeypatch):
    monkeypatch.setattr(render, "POSTGRES_TIMEOUT_SECONDS", 0)
    respond = AsyncMock(return_value=httpx.Response(200, json=TARGET))
    with pytest.raises(TimeoutError):
        asyncio.run(wait_for_postgres(
            render_settings(), PostgresDetails.model_validate(TARGET),
            transport=httpx.MockTransport(respond),
        ))
    respond.assert_awaited_once()
