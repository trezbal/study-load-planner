"""Megszakítható műveletek. Bizonytalan kimenetelnél először csak olvasunk."""

import asyncio
from urllib.parse import urlencode

import httpx

from maintenance.backup import restore_render
from maintenance.deletion import delete_source
from maintenance.providers.connections import PostgresConnections
from maintenance.providers.render import (
    PostgresDetails, build_postgres_payload, create_postgres, get_with_retry, render_client,
    target_differences,
)
from maintenance.providers.service import check_service_for_database, service_info, switch_database
from maintenance.state import StateError, Step, SwapRun, SwapState


async def delete_or_check(
    run: SwapRun, *, approved_source_id: str, transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """A DELETE elküldése előtt mentünk. Megszakítás után csak a hiányát ellenőrizzük."""
    run.check_open()
    state = run.state
    if approved_source_id != state.source.id or state.backup_path is None:
        raise StateError("A forrás törléséhez engedély és végső mentés szükséges.")
    if state.step == Step.BACKED_UP:
        await delete_source(
            run.settings, state.source, state.backup_path,
            approved_source_id=approved_source_id, transport=transport,
            before_delete=lambda: run.advance(Step.DELETING),
        )
    elif state.step == Step.DELETING:
        async with render_client(run.settings, transport) as client:
            info = await service_info(client, run.settings)
            check_service_for_database(info, state.source)
            try:
                await get_with_retry(client, f"postgres/{state.source.id}")
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 404:
                    raise
            else:
                raise StateError("A forrás még látható. A törlést nem ismételjük meg.")
    else:
        raise StateError("A futás nem a törlési lépésnél tart.")
    run.advance(Step.DELETED)


def _target_template(state: SwapState) -> PostgresDetails:
    """Az első azonosítás után a Render által kiosztott pontos belső nevet várjuk."""
    return state.source.model_copy(update={
        "name": state.target_name, "database_name": state.target_db_name,
    })


async def find_target(
    run: SwapRun, *, transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresDetails:
    """Ismert azonosítóval közvetlenül keresünk, elveszett válasznál a futás nevével."""
    run.check_open()
    state = run.state
    async with render_client(run.settings, transport) as client:
        if state.target_id:
            response = await get_with_retry(client, f"postgres/{state.target_id}")
            target = PostgresDetails.model_validate_json(response.content)
        elif state.step == Step.CREATING:
            query = urlencode({"ownerId": state.source.owner_id, "name": state.target_name, "limit": 2})
            response = await get_with_retry(client, f"postgres?{query}")
            matches = response.json()
            if not isinstance(matches, list) or len(matches) != 1 or not isinstance(matches[0], dict):
                raise StateError("A keresésnek pontosan egy célpéldányt kell visszaadnia.")
            target = PostgresDetails.model_validate(matches[0].get("postgres"))
        else:
            raise StateError("A cél létrehozása még nem kezdődött meg.")

    if target.id == state.source.id or (state.target_id and target.id != state.target_id):
        raise StateError("A megtalált példány azonosítója hibás.")
    differences = target_differences(
        _target_template(state), target, allow_suffix=state.step == Step.CREATING,
    )
    if differences:
        raise StateError("Az új példány eltérő mezői: " + ", ".join(differences))
    return target


async def create_or_find(
    run: SwapRun, *, transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresDetails:
    """A létrehozást egyszer kérjük. Elveszett válasznál azonosítsuk a létező példányt."""
    if run.state.step == Step.DELETED:
        run.advance(Step.CREATING)
        target = await create_postgres(run.settings, _target_template(run.state), transport=transport)
    elif run.state.step == Step.CREATING:
        target = await find_target(run, transport=transport)
    else:
        raise StateError("A futás nem a létrehozási lépésnél tart.")
    run.advance(Step.CREATED, target_id=target.id, target_database_name=target.database_name)
    return target


def _check_target(run: SwapRun, target: PostgresDetails) -> None:
    run.check_open()
    if (
        target.id != run.state.target_id
        or build_postgres_payload(target) != build_postgres_payload(_target_template(run.state))
    ):
        raise StateError("A cél nem a mentett futáshoz tartozik.")


async def restore_or_check(
    run: SwapRun, target: PostgresDetails, connections: PostgresConnections,
) -> None:
    """Ha a commit már megtörtént, csak teljes tartalmi egyezésnél lépünk tovább."""
    _check_target(run, target)
    resume = run.state.step == Step.RESTORING
    if not resume:
        run.advance(Step.RESTORING)
    await asyncio.to_thread(
        restore_render, run.settings, target, connections, run.state.require_backup_path(), resume=resume,
    )
    run.advance(Step.RESTORED)


async def switch_or_check(
    run: SwapRun, target: PostgresDetails, connections: PostgresConnections,
    *, transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Bizonytalan deploy után újabb telepítés helyett csak a futó backendet ellenőrizd."""
    _check_target(run, target)
    resume = run.state.step == Step.SWITCHING
    if not resume:
        run.advance(Step.SWITCHING)
    await switch_database(
        run.settings, target, connections, source_database_name=run.state.source.database_name,
        transport=transport, check_only=resume,
    )
    run.advance(Step.SWITCHED)
