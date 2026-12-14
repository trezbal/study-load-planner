"""Render API-kliens és a PostgreSQL-példány állapotának lekérdezése."""

import asyncio
import logging

import httpx
from pydantic import AliasPath, AwareDatetime, BaseModel, ConfigDict, Field

from maintenance.config import MaintenanceSettings

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
RETRYABLE_CODES = {408, 429, 500, 502, 503, 504}


class PostgresStatus(BaseModel):
    """A Render válaszából csak az ellenőrzéshez szükséges mezőket tartjuk meg."""

    model_config = ConfigDict(hide_input_in_errors=True)

    id: str
    status: str = Field(pattern=r"^[a-z_]+$", max_length=50)
    expires_at: AwareDatetime | None = Field(default=None, alias="expiresAt")


class PostgresDetails(PostgresStatus):
    """A példánycsere tervezéséhez szükséges adatok, kapcsolati adatok nélkül."""

    name: str = Field(min_length=1, pattern=r"^[^\p{Cc}]+$")
    plan: str = Field(pattern=r"^[a-z0-9._-]+$")
    region: str = Field(pattern=r"^[a-z0-9-]+$")
    version: str = Field(pattern=r"^[0-9]+$")
    disk_size_gb: int | None = Field(default=None, alias="diskSizeGB", gt=0)
    database_name: str = Field(alias="databaseName", min_length=1, repr=False)
    owner_id: str = Field(validation_alias=AliasPath("owner", "id"), min_length=1, repr=False)
    environment_id: str | None = Field(default=None, alias="environmentId", repr=False)


def render_client(
    settings: MaintenanceSettings, transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """A hitelesített klienst csak a Render API-hoz használjuk."""
    return httpx.AsyncClient(
        base_url="https://api.render.com/v1/",
        headers={"Authorization": f"Bearer {settings.render_api_key.get_secret_value()}"},
        timeout=10,
        transport=transport,
    )


async def get_with_retry(client: httpx.AsyncClient, url: str) -> httpx.Response:
    """Átmeneti hiba után egy, majd két másodperc múlva próbáld újra a GET-et."""
    attempt = 1
    while True:
        try:
            response = await client.get(url)
        except httpx.TransportError:
            if attempt == MAX_ATTEMPTS:
                raise
        else:
            if response.status_code not in RETRYABLE_CODES or attempt == MAX_ATTEMPTS:
                response.raise_for_status()
                return response

        logger.warning("Átmeneti Render-hiba. Újabb próbálkozás %s mp múlva.", attempt)
        await asyncio.sleep(attempt)
        attempt += 1


async def _get_postgres_data(
    settings: MaintenanceSettings,
    transport: httpx.AsyncBaseTransport | None,
) -> dict:
    """Az állapot és a részletes adatok ugyanarról a végpontról érkeznek."""
    async with render_client(settings, transport) as client:
        response = await get_with_retry(client, f"postgres/{settings.render_postgres_id}")

    data = response.json()
    if not isinstance(data, dict) or data.get("id") != settings.render_postgres_id:
        raise ValueError("A válasz másik adatbázishoz tartozik.")
    return data


async def get_postgres_status(
    settings: MaintenanceSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresStatus:
    """Az időzített ellenőrzéshez elég az állapot és a lejárat."""
    data = await _get_postgres_data(settings, transport)
    return PostgresStatus.model_validate(data)


async def get_postgres_details(
    settings: MaintenanceSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresDetails:
    """Kérdezd le a forráspéldány beállításait módosítás nélkül."""
    data = await _get_postgres_data(settings, transport)
    return PostgresDetails.model_validate(data)
