"""A csere előfeltételei. A Renderen kizárólag olvasási kéréseket végzünk."""

import asyncio
from datetime import UTC, datetime
import logging
import os
from tempfile import TemporaryFile
from urllib.parse import urlencode

import httpx
from sqlalchemy import text

from maintenance import backup, local_restore
from maintenance.config import BackupSettings, ServiceSettings
from maintenance.providers.connections import source_connections
from maintenance.providers.render import (
    PostgresDetails, build_postgres_payload, get_postgres_details, get_with_retry, render_client,
)
from maintenance.providers.service import (
    ServiceError, check_service_for_database, read_health, service_info,
)

logger = logging.getLogger(__name__)


async def check_service(settings: ServiceSettings, source: PostgresDetails, transport) -> dict:
    async with render_client(settings, transport) as client:
        info = await service_info(client, settings)
    check_service_for_database(info, source)
    details = info["serviceDetails"]
    if details.get("healthCheckPath") != "/health":
        raise ServiceError("A Render Health Check Path értéke legyen /health.")
    return details


async def _check_quota(client: httpx.AsyncClient, source: PostgresDetails) -> None:
    """A munkaterület egyetlen aktív Free helyét a megadott forrás foglalja."""
    query = urlencode({"ownerId": source.owner_id, "suspended": "not_suspended", "limit": 100})
    rows = (await get_with_retry(client, f"postgres?{query}")).json()
    if not isinstance(rows, list) or len(rows) >= 100:
        raise ServiceError("A munkaterület teljes példánylistája nem ellenőrizhető.")
    free = []
    for row in rows:
        item = row.get("postgres") if isinstance(row, dict) else None
        if not isinstance(item, dict) or not item.get("plan"):
            raise ServiceError("Hiányos adatbázislista a kvóta ellenőrzésekor.")
        if item["plan"] == "free":
            free.append(item.get("id"))
    if free != [source.id]:
        raise ServiceError("Nem igazolható, hogy a kijelölt forrás az egyetlen aktív Free példány.")


def _check_backup(settings: BackupSettings) -> None:
    """A végső mentés előtt ellenőrizzük a tényleges tárolót és a két tábla olvasását."""
    backup.BACKUP_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryFile(dir=backup.BACKUP_DIR) as probe:
        probe.write(b"test")
        probe.flush()
        os.fsync(probe.fileno())
    local_restore.check_docker()
    engine = backup.render_engine(backup.render_source_url(settings))
    try:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SELECT * FROM subjects LIMIT 0"))
            connection.execute(text("SELECT * FROM tasks LIMIT 0"))
    finally:
        engine.dispose()


async def preflight(
    settings: ServiceSettings, *, transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[PostgresDetails, BackupSettings, dict]:
    """Ellenőrizd a forrást még a karbantartás és a futás rögzítése előtt."""
    source = await get_postgres_details(settings, transport=transport)
    build_postgres_payload(source)
    if source.status != "available" or (source.expires_at and source.expires_at <= datetime.now(UTC)):
        raise ServiceError("A forrás nem elérhető vagy már lejárt. Normál csere nem indítható.")
    if source.version != "17":
        raise ServiceError("A helyi próbavisszaállítás PostgreSQL 17-re van beállítva.")
    details = await check_service(settings, source, transport)
    async with render_client(settings, transport) as client:
        await _check_quota(client, source)
        await get_with_retry(client, f"services/{settings.render_service_id}/deploys?limit=1")
    async with httpx.AsyncClient(
        base_url=settings.render_backend_url, timeout=90, transport=transport,
    ) as backend:
        await read_health(backend, check_database=True)

    addresses = await source_connections(settings, source, transport=transport)
    config = BackupSettings(
        _env_file=None, render_postgres_id=source.id, database_url=addresses.external_url,
    )
    await asyncio.to_thread(_check_backup, config)
    logger.info(
        "Előellenőrzés sikerült. Free / %s / PostgreSQL %s. A mentési hely és a Docker elérhető. "
        "Az írási és telepítési jogokat a Render felületén kell ellenőrizni.",
        source.region, source.version,
    )
    return source, config, details
