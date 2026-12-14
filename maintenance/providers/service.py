"""A felhős backend írástiltásának lekérdezése és kapcsolása."""

import asyncio
import logging
import re
from typing import Literal

import httpx

from maintenance.config import ServiceSettings
from maintenance.providers.render import get_with_retry, render_client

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


async def read_mode(backend: httpx.AsyncClient) -> bool:
    """Az éppen válaszoló backend beállítását olvassuk ki próbaírás nélkül."""
    response = await get_with_retry(backend, "health")
    mode = response.headers.get("X-Maintenance-Mode")
    if response.json() != {"status": "ok", "component": "backend"}:
        raise ServiceError("A /health válasza nem a várt backendhez tartozik.")
    if mode not in ("true", "false"):
        raise ServiceError("Hiányzó vagy hibás állapotjelzés. Telepítsd az új backendet a Renderen.")
    return mode == "true"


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
        response = await get_with_retry(client, service)
        info = render_data(response)
        details = info.get("serviceDetails")
        if (
            info.get("id") != settings.render_service_id
            or info.get("type") != "web_service"
            or not isinstance(details, dict)
            or details.get("url") != url
        ):
            raise ServiceError("A Web Service azonosítója és a backend címe nem tartozik össze.")

        current = await read_mode(backend)
        if action == "status":
            return current
        if action not in ("on", "off"):
            raise ServiceError("Ismeretlen karbantartási művelet.")
        desired = action == "on"
        if current == desired:
            return current
        if info.get("autoDeployTrigger", info.get("autoDeploy")) not in ("off", "no"):
            raise ServiceError("A kapcsolás előtt ellenőrizd, hogy az Auto-Deploy ki van kapcsolva.")

        response = await client.put(
            f"{service}/env-vars/MAINTENANCE_MODE", json={"value": "true" if desired else "false"}
        )
        response.raise_for_status()
        await redeploy(client, service)
        if await read_mode(backend) != desired:
            raise ServiceError("A futó backend még nem a kért írástiltással válaszol.")
        return desired
