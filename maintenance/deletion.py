"""Az egyetlen Free forráspéldány törlése a végső mentés ellenőrzése után."""

import asyncio
from collections.abc import Callable
import logging
from pathlib import Path

import httpx

from maintenance.backup import load_backup
from maintenance.config import ServiceSettings
from maintenance.local_restore import verify_locally
from maintenance.providers.render import (
    PostgresDetails, build_postgres_payload, get_with_retry, render_client,
)
from maintenance.providers.service import check_service_for_database, service_info
from maintenance.verification import require_locked_database, verify_api_contents

logger = logging.getLogger(__name__)
DELETE_TIMEOUT_SECONDS = 300


class DeletionError(Exception):
    """A törlés nem indítható el, vagy az eredménye nem igazolható."""


async def _wait_until_deleted(client: httpx.AsyncClient, source_id: str) -> None:
    """Csak egy sikeres DELETE után tekintjük a 404-et a törlés igazolásának."""
    async with asyncio.timeout(DELETE_TIMEOUT_SECONDS):
        while True:
            try:
                response = await get_with_retry(client, f"postgres/{source_id}")
            except httpx.HTTPStatusError as error:
                if error.response.status_code == 404:
                    return
                raise
            data = response.json()
            if not isinstance(data, dict) or data.get("id") != source_id:
                raise DeletionError("A törlés ellenőrzésekor eltérő példány válaszolt.")
            await asyncio.sleep(5)


async def delete_source(
    settings: ServiceSettings,
    source: PostgresDetails,
    path: Path,
    *,
    approved_source_id: str,
    before_delete: Callable[[], None] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Az engedélyezett azonosítót a vezérlő külön, a felhasználótól kapja."""
    if approved_source_id != source.id or source.id != settings.render_postgres_id:
        raise DeletionError("A törlési engedély és a beállított forrás nem egyezik.")
    if source.plan != "free" or source.status != "available":
        raise DeletionError("Csak elérhető Free forráspéldány cserélhető.")
    expected = build_postgres_payload(source)
    backup = load_backup(path)
    if backup.source_id != source.id:
        raise DeletionError("A mentés nem az engedélyezett forráshoz tartozik.")

    resource = f"postgres/{source.id}"
    async with (
        render_client(settings, transport) as client,
        httpx.AsyncClient(
            base_url=settings.render_backend_url, timeout=90, transport=transport,
            headers={"Cache-Control": "no-cache"},
        ) as backend,
    ):
        await require_locked_database(backend, source)
        await asyncio.to_thread(verify_locally, backup)

        # A próba közben megváltozhatott a konfiguráció, az adat vagy a mentés.
        info = await service_info(client, settings)
        check_service_for_database(info, source)
        if info["serviceDetails"].get("healthCheckPath") != "/health":
            raise DeletionError("A Render Health Check Path értéke legyen /health.")
        response = await get_with_retry(client, resource)
        current = PostgresDetails.model_validate_json(response.content)
        if (
            current.id != source.id
            or current.status != "available"
            or build_postgres_payload(current) != expected
        ):
            raise DeletionError("A forráspéldány állapota vagy beállításai megváltoztak.")
        await verify_api_contents(backend, backup)
        await require_locked_database(backend, source)
        if load_backup(path) != backup:
            raise DeletionError("A mentés megváltozott a próbavisszaállítás óta.")

        # Bizonytalan kimenetelnél soha ne ismételjük meg automatikusan a DELETE-et.
        if before_delete is not None:
            before_delete()
        logger.info("A mentés és a forrás egyezik. Az engedélyezett törlés indítása.")
        try:
            response = await client.delete(resource)
            if response.status_code != 204:
                raise DeletionError(f"A Render nem igazolta a törlést (HTTP {response.status_code}).")
            await _wait_until_deleted(client, source.id)
        except (httpx.HTTPError, TimeoutError, ValueError):
            raise DeletionError(
                "A törlés eredménye bizonytalan. Ellenőrizd a Renderen a forrás állapotát."
            ) from None
    logger.info("A Render visszaigazolta a forráspéldány törlését.")
