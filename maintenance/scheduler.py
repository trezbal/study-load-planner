"""Az állapotfigyelés és a külön engedélyezett, egyszeri karbantartás időzítése."""

import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime
import fcntl
import logging
from pathlib import Path

import httpx

from maintenance.config import MaintenanceSettings, ServiceSettings
from maintenance.controller import run_swap
from maintenance.providers.render import RETRYABLE_CODES, PostgresStatus, get_postgres_details, get_postgres_status
from maintenance.state import StateError, Step, read_state

logger = logging.getLogger(__name__)
LOCK_FILE = Path(__file__).resolve().parents[1] / "maintenance_state" / "scheduler.lock"


def active_settings(settings: MaintenanceSettings) -> MaintenanceSettings:
    """A mentett új azonosító az állapotlekérdezésekre érvényes, törlést nem engedélyez."""
    state = read_state()
    if state and state.active_id and state.source.id == settings.render_postgres_id:
        return settings.model_copy(update={"render_postgres_id": state.active_id})
    return settings


async def check_once(settings: MaintenanceSettings, *, details: bool = False) -> PostgresStatus:
    """Naplózd az állapotot és a lejáratot, külön kérésre a példány jellemzőit is."""
    settings = active_settings(settings)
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
    return database


@contextmanager
def scheduler_lock():
    """Az egyszeri időzítés és a folyamatos figyelés ugyanazt a zárat használja."""
    LOCK_FILE.parent.mkdir(exist_ok=True)
    with LOCK_FILE.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


async def watch(settings: MaintenanceSettings) -> None:
    """Ellenőrizz azonnal, majd az előző ellenőrzés végétől várj a következőig."""
    with scheduler_lock():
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


async def _wait_until(settings: ServiceSettings, when: datetime) -> None:
    """Csak a sikeres, esedékes állapotellenőrzés után térünk vissza."""
    if when.tzinfo is None or when <= datetime.now(UTC):
        raise StateError("A tervezett időpont legyen jövőbeli, időzónával együtt.")
    logger.info("Egyszeri karbantartás tervezett kezdete: %s", when.astimezone(UTC))
    while True:
        database = await check_once(settings)
        if database.id != settings.render_postgres_id or database.status != "available":
            raise StateError("A kijelölt forrás megváltozott vagy nem elérhető.")
        now = datetime.now(UTC)
        if database.expires_at and max(when, now) >= database.expires_at:
            raise StateError("A karbantartásnak a lejárat előtt kell kezdődnie.")
        remaining = (when - now).total_seconds()
        if remaining <= 0:
            return
        await asyncio.sleep(min(remaining, settings.check_interval_seconds))


async def execute_swap(
    settings: ServiceSettings, approved_source_id: str, *, when: datetime | None = None,
    resume: bool = False,
) -> None:
    """Az engedély kizárólag a megadott forrás egyszeri cseréjére szól."""
    state = read_state()
    if resume:
        if when or not state or state.source.id != approved_source_id:
            raise StateError("Nincs ilyen engedélyezett, folytatható futás.")
    elif approved_source_id != settings.render_postgres_id:
        raise StateError("A törlési engedély nem a beállított forrásra vonatkozik.")
    elif state and (state.step != Step.DONE or state.active_id != approved_source_id):
        raise StateError("Befejezetlen csere vagy már lecserélt forrás. Ellenőrizd a --state kimenetét.")

    if when:
        with scheduler_lock():
            await _wait_until(settings, when)
    result = await run_swap(settings, approved_source_id=approved_source_id, resume=resume)
    logger.info("A csere lezárult. Az új aktív példány ellenőrzése következik.")
    active = await check_once(settings)
    if active.id != result.active_id or active.status != "available":
        raise StateError("Az új aktív példány elérhetősége nem igazolható.")
