"""Az új Render-adatbázis külső és belső kapcsolati címeinek lekérdezése."""

import httpx
from pydantic import BaseModel, ConfigDict, SecretStr
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from maintenance.config import MaintenanceSettings
from maintenance.providers.render import PostgresDetails, get_with_retry, render_client


class PostgresConnections(BaseModel):
    """A külső cím a visszaállítóhoz, a belső a Renderen futó backendhez kell."""

    model_config = ConfigDict(hide_input_in_errors=True, frozen=True)

    external_url: SecretStr
    internal_url: SecretStr


class ConnectionInfoError(Exception):
    """A kapcsolati adatok nélkül is megjeleníthető hiba."""


def validate_target(settings: MaintenanceSettings, target: PostgresDetails) -> None:
    """A forrást akkor se használjuk célként, ha még elérhető."""
    if target.id == settings.render_postgres_id or target.status != "available" or target.plan != "free":
        raise ConnectionInfoError("A cél csak az új, elérhető Free példány lehet.")


def _checked_url(address: str, target: PostgresDetails, *, internal: bool) -> URL:
    """Csak a kiválasztott példány közvetlen, TLS-t használó címét fogadjuk el."""
    try:
        url = make_url(address)
    except (ArgumentError, ValueError, TypeError):
        raise ConnectionInfoError("A Render kapcsolati címe hibás.") from None
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise ConnectionInfoError("A kapott cím nem PostgreSQL-kapcsolat.")
    if not url.username or not url.password or url.database != target.database_name:
        raise ConnectionInfoError("Hiányos kapcsolati adatok vagy eltérő adatbázisnév.")

    host = url.host or ""
    if internal:
        if host != target.id:
            raise ConnectionInfoError("A belső cím nem az új példányhoz tartozik.")
    elif host.split(".")[0] != target.id or not host.endswith(".render.com"):
        raise ConnectionInfoError("A külső cím nem az új Render-példányhoz tartozik.")

    # A lekérdezési paraméterekkel ne lehessen másik gépet vagy adatbázist megadni.
    if url.port not in (None, 5432) or set(url.query) - {"sslmode"}:
        raise ConnectionInfoError("Váratlan port vagy kapcsolati paraméter.")
    tls = url.query.get("sslmode", "require")
    if tls != "require" and (internal or tls not in ("verify-ca", "verify-full")):
        raise ConnectionInfoError("A kapcsolati cím TLS-beállítása hibás.")
    return url.set(drivername="postgresql+psycopg", query={"sslmode": tls})


def restore_url(
    settings: MaintenanceSettings, target: PostgresDetails, connections: PostgresConnections,
) -> URL:
    """Írás előtt ellenőrizd újra, hogy a külső cím az új példányra mutat."""
    validate_target(settings, target)
    return _checked_url(connections.external_url.get_secret_value(), target, internal=False)


def backend_database_url(
    settings: MaintenanceSettings, target: PostgresDetails, connections: PostgresConnections,
) -> SecretStr:
    """A backend kizárólag az ellenőrzött új példány belső címét kapja meg."""
    validate_target(settings, target)
    url = _checked_url(connections.internal_url.get_secret_value(), target, internal=True)
    return SecretStr(url.render_as_string(hide_password=False))


async def get_postgres_connections(
    settings: MaintenanceSettings,
    target: PostgresDetails,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresConnections:
    """A wait_for_postgres által ellenőrzött új példányhoz kérj kapcsolati adatokat."""
    validate_target(settings, target)
    return await _read_connections(settings, target, transport)


async def source_connections(
    settings: MaintenanceSettings, source: PostgresDetails, *, transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresConnections:
    """A mentéshez csak az előre kijelölt forrás címe kérhető le."""
    if source.id != settings.render_postgres_id or source.status != "available" or source.plan != "free":
        raise ConnectionInfoError("A kijelölt Free forrás nem elérhető.")
    return await _read_connections(settings, source, transport)


async def _read_connections(
    settings: MaintenanceSettings, target: PostgresDetails, transport: httpx.AsyncBaseTransport | None,
) -> PostgresConnections:
    async with render_client(settings, transport) as client:
        response = await get_with_retry(client, f"postgres/{target.id}/connection-info")

    try:
        data = response.json()
        external = _checked_url(data["externalConnectionString"], target, internal=False)
        internal = _checked_url(data["internalConnectionString"], target, internal=True)
    except (ValueError, KeyError, TypeError):
        raise ConnectionInfoError("A Render kapcsolati válasza hiányos vagy hibás.") from None

    if external.username != internal.username or external.password != internal.password:
        raise ConnectionInfoError("A két cím hitelesítési adatai eltérnek.")
    return PostgresConnections(
        external_url=SecretStr(external.render_as_string(hide_password=False)),
        internal_url=SecretStr(internal.render_as_string(hide_password=False)),
    )
