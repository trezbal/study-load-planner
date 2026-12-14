"""Az átállított backend tartalmi ellenőrzése és visszagörgetett próbaírás."""

import asyncio
import logging
from pathlib import Path

import httpx
from sqlalchemy import URL
from sqlalchemy.exc import SQLAlchemyError

from backend.database import database_fingerprint
from maintenance.backup import Backup, BackupError, checked_restore_inputs, probe_write, render_engine
from maintenance.config import ServiceSettings
from maintenance.providers.connections import PostgresConnections
from maintenance.providers.render import PostgresDetails, get_with_retry
from maintenance.providers.service import ServiceError, read_health

logger = logging.getLogger(__name__)


async def _check_rows(backend: httpx.AsyncClient, path: str, expected: list[dict]) -> None:
    """A mentés azonosító szerint rendezett, a felület viszont név szerint is listázhat."""
    response = await get_with_retry(backend, path)
    try:
        rows = response.json()
    except ValueError:
        raise ServiceError(f"A /{path} válasza nem érvényes JSON.") from None
    if not isinstance(rows, list) or not all(
        isinstance(row, dict) and type(row.get("id")) is int for row in rows
    ):
        raise ServiceError(f"A /{path} válasza nem a várt lista.")
    if sorted(rows, key=lambda row: row["id"]) != expected:
        raise ServiceError(f"A /{path} tartalma eltér a mentéstől.")


async def verify_api_contents(backend: httpx.AsyncClient, backup: Backup) -> None:
    """Hasonlítsd össze az összes mentett mezőt és a feladatokhoz tartozó tantárgynevet."""
    subjects = backup.contents.subjects
    tasks = backup.contents.tasks
    await _check_rows(backend, "subjects", [row.model_dump(mode="json") for row in subjects])

    names = {subject.id: subject.name for subject in subjects}
    expected_tasks = []
    for task in tasks:
        if task.subject_id not in names:
            raise BackupError("A mentésben hiányzik egy feladat tantárgya.")
        row = task.model_dump(mode="json")
        row["subject_name"] = names[task.subject_id]
        expected_tasks.append(row)
    await _check_rows(backend, "tasks", expected_tasks)
    logger.info("Az API tartalma egyezik a mentéssel. %d tantárgy, %d feladat.", len(subjects), len(tasks))


async def require_locked_database(backend: httpx.AsyncClient, database: PostgresDetails) -> None:
    """A backend a várt példányhoz kapcsolódjon, aktív írástiltással."""
    locked, fingerprint = await read_health(backend, check_database=True)
    if not locked or fingerprint != database_fingerprint(database.id, database.database_name):
        raise ServiceError("Az adatbázis vagy az írástiltás nem igazolható.")


def _probe_render(url: URL, backup: Backup) -> None:
    engine = render_engine(url)
    try:
        probe_write(engine, backup)
    except SQLAlchemyError:
        raise BackupError("Az új adatbázis próbaírása sikertelen.") from None
    finally:
        engine.dispose()


async def verify_switch(
    settings: ServiceSettings,
    target: PostgresDetails,
    connections: PostgresConnections,
    path: Path,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Az ellenőrzés siker esetén is bekapcsolva hagyja a karbantartási módot."""
    backup, url = checked_restore_inputs(settings, target, connections, path)
    async with httpx.AsyncClient(
        base_url=settings.render_backend_url, timeout=90, transport=transport,
        headers={"Cache-Control": "no-cache"},
    ) as backend:
        await require_locked_database(backend, target)
        await verify_api_contents(backend, backup)
        await require_locked_database(backend, target)
        await asyncio.to_thread(_probe_render, url, backup)
        await require_locked_database(backend, target)
    logger.info("A próbaírás és a visszagörgetés sikerült. Az írástiltás aktív.")
