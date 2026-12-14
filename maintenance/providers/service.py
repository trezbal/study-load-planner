"""A felhős backend írástiltása és adatbázisának átállítása."""

import asyncio
import logging
import re
from typing import Literal

import httpx

from backend.database import database_fingerprint
from maintenance.config import ServiceSettings
from maintenance.providers.connections import PostgresConnections, backend_database_url
from maintenance.providers.render import PostgresDetails, get_with_retry, render_client

logger = logging.getLogger(__name__)
Action = Literal["status", "on", "off"]
PENDING = {"created", "queued", "build_in_progress", "pre_deploy_in_progress", "update_in_progress"}


class ServiceError(Exception):
    """A felhős backend állapota nem igazolható."""


def render_data(response: httpx.Response) -> dict:
    """Hibás válasznál a tartalom naplózása nélkül álljunk meg."""
    data = response.json()
    if not isinstance(data, dict):
        raise ServiceError("A Render válasza nem a várt formátumú.")
    return data


async def service_info(client: httpx.AsyncClient, settings: ServiceSettings) -> dict:
    """Az API-kulccsal elért szolgáltatás egyezzen a nyilvános backenddel."""
    response = await get_with_retry(client, f"services/{settings.render_service_id}")
    info = render_data(response)
    details = info.get("serviceDetails")
    if (
        info.get("id") != settings.render_service_id
        or info.get("type") != "web_service"
        or not isinstance(details, dict)
        or details.get("url") != settings.render_backend_url.rstrip("/")
    ):
        raise ServiceError("A Web Service azonosítója és a backend címe nem tartozik össze.")
    return info


def require_manual_deploy(info: dict) -> None:
    if info.get("autoDeployTrigger", info.get("autoDeploy")) not in ("off", "no"):
        raise ServiceError("A kapcsolás előtt ellenőrizd, hogy az Auto-Deploy ki van kapcsolva.")


def check_service_for_database(info: dict, database: PostgresDetails) -> None:
    """A belső adatbáziscím csak azonos munkaterületen és régióban használható."""
    require_manual_deploy(info)
    if (
        info.get("ownerId") != database.owner_id
        or info["serviceDetails"].get("region") != database.region
    ):
        raise ServiceError("A backend és az adatbázis munkaterülete vagy régiója eltér.")


async def read_health(
    backend: httpx.AsyncClient, *, check_database: bool = False,
) -> tuple[bool, str | None]:
    """Olvasd ki az írástiltást és karbantartáskor az adatbázis ellenőrző értékét."""
    path = "health/db" if check_database else "health"
    component = "database" if check_database else "backend"
    response = await get_with_retry(backend, path)
    mode = response.headers.get("X-Maintenance-Mode")
    if response.json() != {"status": "ok", "component": component}:
        raise ServiceError(f"A /{path} válasza nem a várt backendhez tartozik.")
    if mode not in ("true", "false"):
        raise ServiceError("Hiányzó vagy hibás állapotjelzés. Telepítsd az új backendet a Renderen.")
    return mode == "true", response.headers.get("X-Database-Fingerprint")


async def redeploy(client: httpx.AsyncClient, service: str) -> None:
    """A legutóbbi buildet indítsd újra az új környezettel, és várd meg a telepítést."""
    response = await client.post(f"{service}/deploys", json={"deployMode": "deploy_only"})
    response.raise_for_status()
    if not response.content:
        raise ServiceError("A Render nem adott vissza telepítési azonosítót.")
    deploy_id = render_data(response).get("id")
    if not isinstance(deploy_id, str) or not re.fullmatch(r"dep-[a-z0-9]+", deploy_id):
        raise ServiceError("Érvénytelen telepítési azonosító.")

    logger.info("Telepítés elindítva. Várakozás a Renderre.")
    async with asyncio.timeout(600):
        while True:
            response = await get_with_retry(client, f"{service}/deploys/{deploy_id}")
            deploy = render_data(response)
            if deploy.get("id") != deploy_id:
                raise ServiceError("A Render másik telepítés állapotát adta vissza.")
            status = deploy.get("status")
            if status == "live":
                return
            if not isinstance(status, str) or status not in PENDING:
                raise ServiceError("A telepítés sikertelen, vagy az állapota ismeretlen.")
            await asyncio.sleep(5)


async def maintenance_mode(
    settings: ServiceSettings,
    action: Action,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Csak a beállított szolgáltatást kapcsoljuk, és a futó alkalmazást is ellenőrizzük."""
    service = f"services/{settings.render_service_id}"
    url = settings.render_backend_url.rstrip("/")
    # A nyilvános /health kéréshez soha ne küldjük el a Render API-kulcsot.
    async with (
        render_client(settings, transport) as client,
        httpx.AsyncClient(base_url=url, timeout=90, transport=transport) as backend,
    ):
        info = await service_info(client, settings)
        current, _ = await read_health(backend)
        if action == "status":
            return current
        if action not in ("on", "off"):
            raise ServiceError("Ismeretlen karbantartási művelet.")
        desired = action == "on"
        if current == desired:
            return current
        require_manual_deploy(info)

        response = await client.put(
            f"{service}/env-vars/MAINTENANCE_MODE", json={"value": "true" if desired else "false"}
        )
        response.raise_for_status()
        await redeploy(client, service)
        current, _ = await read_health(backend)
        if current != desired:
            raise ServiceError("A futó backend még nem a kért írástiltással válaszol.")
        return desired


async def switch_database(
    settings: ServiceSettings,
    target: PostgresDetails,
    connections: PostgresConnections,
    *,
    check_only: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Visszaállítás után állítsd át a backendet, az írástiltást hagyd bekapcsolva."""
    database_url = backend_database_url(settings, target, connections)
    service = f"services/{settings.render_service_id}"
    # A létrehozáskor megtartjuk a forrás adatbázisnevét.
    source = database_fingerprint(settings.render_postgres_id, target.database_name)
    expected = database_fingerprint(target.id, target.database_name)

    async with (
        render_client(settings, transport) as client,
        httpx.AsyncClient(
            base_url=settings.render_backend_url, timeout=90, transport=transport,
        ) as backend,
    ):
        info = await service_info(client, settings)
        check_service_for_database(info, target)

        # A régi példány ekkorra már megszűnhetett, ezért itt még nem futtatunk SQL-t.
        locked, current = await read_health(backend)
        if not locked:
            raise ServiceError("Az átállításhoz aktív írástiltás szükséges.")
        if current not in (source, expected):
            raise ServiceError("A backend jelenlegi adatbázisa nem azonosítható.")

        if current == source:
            if check_only:
                raise ServiceError("Még a régi beállítás aktív. Ellenőrizd a Render telepítését.")
            response = await client.put(
                f"{service}/env-vars/DATABASE_URL", json={"value": database_url.get_secret_value()}
            )
            response.raise_for_status()
            await redeploy(client, service)

        locked, current = await read_health(backend, check_database=True)
        if not locked or current != expected:
            raise ServiceError("Az új adatbázis-kapcsolat vagy az írástiltás nem igazolható.")
        logger.info("A backend az új adatbázist használja. Az írástiltás aktív.")
