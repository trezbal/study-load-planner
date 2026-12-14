"""Az engedélyezett Render-példánycsere indítása és folytatása."""

import asyncio
import logging

import httpx

from backend.database import database_fingerprint
from maintenance.backup import backup_render, load_backup, render_source_url
from maintenance.config import BackupSettings, ServiceSettings
from maintenance.providers.connections import get_postgres_connections
from maintenance.providers.render import get_postgres_details, render_client, wait_for_postgres
from maintenance.providers.service import (
    ServiceError, check_service_for_database, maintenance_mode, read_health, service_info,
)
from maintenance.recovery import (
    create_or_find, delete_or_check, find_target, restore_or_check, switch_or_check,
)
from maintenance.state import StateError, Step, SwapRun, SwapState, open_run
from maintenance.verification import require_locked_database, verify_api_contents, verify_switch

logger = logging.getLogger(__name__)


async def _prepare_backup(
    run: SwapRun, backup_settings: BackupSettings | None, backend: httpx.AsyncClient,
    service_details: dict, transport: httpx.AsyncBaseTransport | None,
) -> None:
    """Csak a leállt régi backend és az aktív írástiltás után készülhet végső mentés."""
    source = run.state.source
    if (
        backup_settings is None
        or backup_settings.render_postgres_id != source.id
        or render_source_url(backup_settings).database != source.database_name
    ):
        raise StateError("A mentéshez a kijelölt forrás külső kapcsolata szükséges.")

    # Ha a leállási idő ismeretlen, kivárjuk a Render felső korlátját.
    shutdown_delay = service_details.get("maxShutdownDelaySeconds", 300)
    if type(shutdown_delay) is not int or not 0 <= shutdown_delay <= 300:
        raise ServiceError("A backend leállási ideje nem ellenőrizhető.")

    if run.state.step == Step.STARTED:
        await read_health(backend, check_database=True)
        run.advance(Step.LOCKING)
        await maintenance_mode(run.settings, "on", transport=transport)

    # Megszakított telepítést nem indítunk el másodszor.
    await require_locked_database(backend, source)
    if run.state.step == Step.LOCKING:
        seconds = 60 + shutdown_delay
        logger.info("Várakozás a korábbi backend leállására (%d másodperc).", seconds)
        await asyncio.sleep(seconds)
        await require_locked_database(backend, source)
        run.advance(Step.LOCKED)

    path = await asyncio.to_thread(backup_render, backup_settings)
    run.advance(Step.BACKED_UP, backup_path=path)


async def _replace_database(
    run: SwapRun, backend: httpx.AsyncClient, transport: httpx.AsyncBaseTransport | None,
) -> None:
    """A forrás törlése után a mentett lépés dönti el, melyik művelet szükséges."""
    # A /health/db a két adatbázis közötti időszakban nem tud SQL-t futtatni.
    locked, current = await read_health(backend)
    source = run.state.source
    expected = {database_fingerprint(source.id, source.database_name)}
    if run.state.step in (Step.SWITCHING, Step.SWITCHED) and run.state.target_id:
        expected.add(database_fingerprint(run.state.target_id, source.database_name))
    if not locked or current not in expected:
        raise ServiceError("A backend beállítása vagy írástiltása megváltozott.")

    if run.state.step in (Step.DELETED, Step.CREATING):
        target = await create_or_find(run, transport=transport)
    else:
        target = await find_target(run, transport=transport)

    if run.state.step == Step.CREATED:
        target = await wait_for_postgres(run.settings, target, transport=transport)
        run.advance(Step.READY)

    connections = await get_postgres_connections(run.settings, target, transport=transport)
    if run.state.step in (Step.READY, Step.RESTORING):
        await restore_or_check(run, target, connections)
    if run.state.step in (Step.RESTORED, Step.SWITCHING):
        await switch_or_check(run, target, connections, transport=transport)
    if run.state.step == Step.SWITCHED:
        await verify_switch(
            run.settings, target, connections, run.state.require_backup_path(), transport=transport,
        )
        # Az új aktív azonosító már az írástiltás feloldása előtt lemezre kerül.
        run.advance(Step.VERIFIED)


async def _finish(
    run: SwapRun, backend: httpx.AsyncClient, transport: httpx.AsyncBaseTransport | None,
) -> None:
    if run.state.step == Step.VERIFIED:
        run.advance(Step.UNLOCKING)
        await maintenance_mode(run.settings, "off", transport=transport)

    # Ha a feloldás közben álltunk le, már csak az eredményt ellenőrizzük.
    locked, _ = await read_health(backend, check_database=True)
    if locked:
        raise ServiceError("Az írástiltás még aktív. Ellenőrizd a feloldás telepítését.")
    run.advance(Step.DONE)


async def run_swap(
    settings: ServiceSettings,
    *,
    approved_source_id: str,
    backup_settings: BackupSettings | None = None,
    resume: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SwapState:
    """Új cserét csak külön forrásengedéllyel indít. Folytatáskor nem kér új forrást."""
    if not resume and approved_source_id != settings.render_postgres_id:
        raise StateError("A törlési engedély másik forrásra vonatkozik.")
    source = None if resume else await get_postgres_details(settings, transport=transport)
    with open_run(settings, source) as run:
        if approved_source_id != run.state.source.id:
            raise StateError("A törlési engedély eltér a mentett forrástól.")
        if run.state.step == Step.DONE:
            return run.state

        async with render_client(settings, transport) as client:
            info = await service_info(client, settings)
        check_service_for_database(info, run.state.source)
        details = info["serviceDetails"]
        if details.get("healthCheckPath") != "/health":
            raise ServiceError("A Render Health Check Path értéke legyen /health.")

        async with httpx.AsyncClient(
            base_url=settings.render_backend_url, timeout=90, transport=transport,
            headers={"Cache-Control": "no-cache"},
        ) as backend:
            # Az egymást követő feltételek mindig a legutóbb mentett lépést vizsgálják.
            if run.state.step in (Step.STARTED, Step.LOCKING, Step.LOCKED):
                await _prepare_backup(run, backup_settings, backend, details, transport)

            if run.state.step in (Step.BACKED_UP, Step.DELETING):
                await delete_or_check(run, approved_source_id=approved_source_id, transport=transport)

            if run.state.step == Step.VERIFIED:
                # Ha itt szakadt meg a futás, a korábbi ellenőrzés óta változhattak az adatok.
                target = await find_target(run, transport=transport)
                await require_locked_database(backend, target)
                await verify_api_contents(backend, load_backup(run.state.require_backup_path()))
            elif run.state.step != Step.UNLOCKING:
                await _replace_database(run, backend, transport)

            await _finish(run, backend, transport)
            return run.state
