"""Egyszeri vagy rendszeres, csak olvasó Render-állapotellenőrzés."""

import asyncio
from datetime import UTC, datetime
import fcntl
import logging
from pathlib import Path

import httpx

from maintenance.config import MaintenanceSettings
from maintenance.providers.render import RETRYABLE_CODES, get_postgres_details, get_postgres_status

logger = logging.getLogger(__name__)
LOCK_FILE = Path(__file__).resolve().parents[1] / "maintenance_state" / "scheduler.lock"


async def check_once(settings: MaintenanceSettings, *, details: bool = False) -> None:
    """Naplózd az állapotot és a lejáratot, külön kérésre a példány jellemzőit is."""
    if details:
        database = await get_postgres_details(settings)
        disk = f"{database.disk_size_gb} GB" if database.disk_size_gb is not None else "nincs megadva"
        logger.info(
            "Példány: %s | Csomag: %s | Régió: %s | PostgreSQL: %s | Tárhely: %s",
            database.name, database.plan, database.region, database.version, disk,
        )
    else:
        database = await get_postgres_status(settings)

    expiry = "nincs megadva"
    if database.expires_at is not None:
        expiry = database.expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    logger.info("Render PostgreSQL állapot: %s | Lejárat: %s", database.status, expiry)
    if database.expires_at is not None and database.expires_at <= datetime.now(UTC):
        logger.warning("Az adatbázis lejárati ideje elmúlt.")


async def watch(settings: MaintenanceSettings) -> None:
    """Ellenőrizz azonnal, majd az előző ellenőrzés végétől várj a következőig."""
    LOCK_FILE.parent.mkdir(exist_ok=True)
    with LOCK_FILE.open("a") as lock:
        # A fájl bezárásakor a rendszer automatikusan feloldja a zárolást.
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        interval = settings.check_interval_seconds
        logger.info("Időzített ellenőrzés elindult. Várakozási idő: %s mp.", interval)
        while True:
            try:
                await check_once(settings)
            except httpx.HTTPStatusError as error:
                code = error.response.status_code
                if code not in RETRYABLE_CODES:
                    raise
                logger.warning("Render HTTP %s. Folytatás a következő ellenőrzéskor.", code)
            except httpx.TransportError:
                logger.warning("Hálózati hiba. Folytatás a következő ellenőrzéskor.")
            await asyncio.sleep(interval)
