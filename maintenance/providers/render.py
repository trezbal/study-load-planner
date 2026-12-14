"""Render API-kliens és a PostgreSQL-példány állapotának lekérdezése."""

import asyncio
import logging

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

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


async def get_postgres_status(
    settings: MaintenanceSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresStatus:
    """Kérdezd le és ellenőrizd a beállított adatbázispéldány állapotát."""
    async with render_client(settings, transport) as client:
        response = await get_with_retry(client, f"postgres/{settings.render_postgres_id}")

    database = PostgresStatus.model_validate_json(response.content)
    if database.id != settings.render_postgres_id:
        raise ValueError("A válasz másik adatbázishoz tartozik.")
    return database
