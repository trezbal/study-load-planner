"""Kapcsolati címek ellenőrzése fiktív Render-válaszokkal, hálózat nélkül."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from maintenance.providers.connections import ConnectionInfoError, get_postgres_connections
from maintenance.providers.render import PostgresDetails
from maintenance.config import MaintenanceSettings

EXTERNAL = "postgresql://tester:fake%40pass@dpg-new.frankfurt-postgres.render.com:5432/planner"
INTERNAL = "postgres://tester:fake%40pass@dpg-new/planner"


def query(handler, **changes):
    settings = MaintenanceSettings(
        _env_file=None, render_api_key=SecretStr("test-key"), render_postgres_id="dpg-source"
    )
    target = PostgresDetails.model_validate({
        "id": "dpg-new", "name": "planner", "databaseName": "planner", "status": "available",
        "plan": "free", "region": "frankfurt", "version": "17", "owner": {"id": "tea-test"},
        **changes,
    })
    return asyncio.run(get_postgres_connections(
        settings, target, transport=httpx.MockTransport(handler)
    ))


def test_target_urls_are_ready_for_psycopg_and_masked(caplog):
    def respond(request):
        assert request.method == "GET"
        assert str(request.url) == "https://api.render.com/v1/postgres/dpg-new/connection-info"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={
            "externalConnectionString": EXTERNAL + "?sslmode=verify-full",
            "internalConnectionString": INTERNAL,
            "password": "unused-secret",
        })

    addresses = query(respond)
    external = make_url(addresses.external_url.get_secret_value())
    internal = make_url(addresses.internal_url.get_secret_value())
    assert external.drivername == internal.drivername == "postgresql+psycopg"
    assert external.host == "dpg-new.frankfurt-postgres.render.com"
    assert internal.host == "dpg-new"
    assert external.password == internal.password == "fake@pass"
    assert external.query["sslmode"] == "verify-full"
    assert internal.query["sslmode"] == "require"
    output = repr(addresses) + addresses.model_dump_json() + caplog.text
    for private in ("fake", "tester", "unused-secret", "test-key"):
        assert private not in output


@pytest.mark.parametrize("change", [{"id": "dpg-source"}, {"status": "creating"}, {"plan": "pro"}])
def test_ineligible_target_stops_before_request(change):
    respond = AsyncMock()
    with pytest.raises(ConnectionInfoError):
        query(respond, **change)
    respond.assert_not_awaited()


@pytest.mark.parametrize(("external", "internal"), [
    (EXTERNAL.replace("dpg-new", "dpg-source"), INTERNAL),
    (EXTERNAL, INTERNAL.replace("dpg-new", "dpg-other")),
    (EXTERNAL, INTERNAL.replace("planner", "other")),
    (EXTERNAL + "?host=other", INTERNAL),
    (EXTERNAL, INTERNAL + "?sslmode=disable"),
    (EXTERNAL, INTERNAL.replace("fake", "different")),
    ("invalid-fake-secret", INTERNAL),
    (EXTERNAL, None),
])
def test_invalid_connections_fail_without_exposing_credentials(external, internal, caplog):
    def respond(request):
        return httpx.Response(200, json={
            "externalConnectionString": external, "internalConnectionString": internal,
        })

    with pytest.raises(ConnectionInfoError) as error:
        query(respond)
    output = str(error.value) + caplog.text
    assert "fake" not in output and "tester" not in output
