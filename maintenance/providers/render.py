"""Render API-kliens PostgreSQL-példányok lekérdezéséhez és létrehozásához."""

import asyncio
import logging
import re

import httpx
from pydantic import AliasPath, AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from maintenance.config import MaintenanceSettings, PostgresId

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
RETRYABLE_CODES = {408, 429, 500, 502, 503, 504}
POSTGRES_TIMEOUT_SECONDS = 600


class PostgresStatus(BaseModel):
    """A Render válaszából csak az ellenőrzéshez szükséges mezőket tartjuk meg."""

    model_config = ConfigDict(hide_input_in_errors=True)

    id: PostgresId
    status: str = Field(pattern=r"^[a-z_]+$", max_length=50)
    expires_at: AwareDatetime | None = Field(default=None, alias="expiresAt")


class AccessRule(BaseModel):
    """A forráson engedélyezett külső hálózat és annak leírása."""

    cidr_block: str = Field(alias="cidrBlock", min_length=1)
    description: str


class PostgresDetails(PostgresStatus):
    """A példánycsere tervezéséhez szükséges adatok, kapcsolati adatok nélkül."""

    name: str = Field(min_length=1, pattern=r"^[^\p{Cc}]+$")
    plan: str = Field(pattern=r"^[a-z0-9._-]+$")
    region: str = Field(pattern=r"^[a-z0-9-]+$")
    version: str = Field(pattern=r"^[0-9]+$")
    disk_size_gb: int | None = Field(default=None, alias="diskSizeGB", gt=0)
    database_name: str = Field(alias="databaseName", min_length=1, repr=False)
    owner_id: str = Field(validation_alias=AliasPath("owner", "id"), min_length=1, repr=False)
    environment_id: str | None = Field(default=None, alias="environmentId", repr=False)
    ip_allow_list: list[AccessRule] | None = Field(default=None, alias="ipAllowList", repr=False)


class PostgresCreationError(Exception):
    """A létrehozás nem indítható el, vagy az eredménye nem igazolható."""


def render_client(
    settings: MaintenanceSettings, transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    """A hitelesített klienst csak a Render API-hoz használjuk."""
    return httpx.AsyncClient(
        base_url="https://api.render.com/v1/",
        headers={"Authorization": f"Bearer {settings.render_api_key.get_secret_value()}"},
        timeout=10,
        transport=transport,
    )


async def get_with_retry(client: httpx.AsyncClient, url: str) -> httpx.Response:
    """Átmeneti hiba után egy, majd két másodperc múlva próbáld újra a GET-et."""
    attempt = 1
    while True:
        try:
            response = await client.get(url)
        except httpx.TransportError:
            if attempt == MAX_ATTEMPTS:
                raise
        else:
            if response.status_code not in RETRYABLE_CODES or attempt == MAX_ATTEMPTS:
                response.raise_for_status()
                return response

        logger.warning("Átmeneti Render-hiba. Újabb próbálkozás %s mp múlva.", attempt)
        await asyncio.sleep(attempt)
        attempt += 1


async def _get_postgres_data(
    client: httpx.AsyncClient,
    postgres_id: PostgresId,
) -> dict:
    """Ellenőrizd, hogy a Render a kért példány adatait adta vissza."""
    response = await get_with_retry(client, f"postgres/{postgres_id}")
    data = response.json()
    if not isinstance(data, dict) or data.get("id") != postgres_id:
        raise ValueError("A válasz másik adatbázishoz tartozik.")
    return data


async def get_postgres_status(
    settings: MaintenanceSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresStatus:
    """Az időzített ellenőrzéshez elég az állapot és a lejárat."""
    async with render_client(settings, transport) as client:
        data = await _get_postgres_data(client, settings.render_postgres_id)
    return PostgresStatus.model_validate(data)


async def get_postgres_details(
    settings: MaintenanceSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresDetails:
    """Kérdezd le a forráspéldány beállításait módosítás nélkül."""
    async with render_client(settings, transport) as client:
        data = await _get_postgres_data(client, settings.render_postgres_id)
    return PostgresDetails.model_validate(data)


def build_postgres_payload(source: PostgresDetails) -> dict:
    """Állítsd össze a létrehozási kérést a forrás előre lekért adataiból."""
    if source.plan != "free":
        raise PostgresCreationError("Csak Free csomagú adatbázis cserélhető.")
    if source.ip_allow_list is None:
        raise PostgresCreationError("A forrás IP-hozzáférési szabályai ismeretlenek.")

    # A Render más sorrendben is visszaadhatja ugyanazokat a hálózatokat.
    rules = sorted(source.ip_allow_list, key=lambda rule: rule.cidr_block)
    payload = {
        "name": source.name,
        "databaseName": source.database_name,
        "ownerId": source.owner_id,
        "plan": "free",
        "region": source.region,
        "version": source.version,
        "ipAllowList": [rule.model_dump(by_alias=True) for rule in rules],
    }
    if source.environment_id:
        payload["environmentId"] = source.environment_id
    return payload


def matches_database_name(requested: str, actual: str) -> bool:
    """A Render az eredeti névhez aláhúzással elválasztott utótagot adhat."""
    return actual == requested or (
        len(actual.encode("utf-8")) <= 63
        and re.fullmatch(re.escape(requested) + r"_[a-z0-9]+", actual) is not None
    )


def target_differences(
    expected: PostgresDetails, actual: PostgresDetails, *, allow_suffix: bool = False,
) -> list[str]:
    """Csak mezőneveket ad vissza, kapcsolati adatokat vagy hálózatokat nem."""
    wanted = build_postgres_payload(expected)
    received = build_postgres_payload(actual)
    differences = []
    for key in sorted(wanted.keys() | received.keys()):
        if wanted.get(key) == received.get(key):
            continue
        if key == "databaseName" and allow_suffix and matches_database_name(
            expected.database_name, actual.database_name,
        ):
            continue
        if key == "ipAllowList" and (
            [rule["cidrBlock"] for rule in wanted[key]] == [rule["cidrBlock"] for rule in received[key]]
        ):
            key = "ipAllowList (csak leírás)"
        differences.append(key)
    return differences


async def create_postgres(
    settings: MaintenanceSettings,
    source: PostgresDetails,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresDetails:
    """Egyszer indítsd el a létrehozást. Az új példány még lehet creating állapotú."""
    if source.id != settings.render_postgres_id:
        raise PostgresCreationError("A megadott forrás eltér a beállított adatbázistól.")
    payload = build_postgres_payload(source)

    # Időtúllépéskor a Render már fogadhatta a POST-ot. Nem küldjük el újra.
    async with render_client(settings, transport) as client:
        response = await client.post("postgres", json=payload)
        response.raise_for_status()

    if response.status_code != 201:
        raise PostgresCreationError("A Render nem igazolta a létrehozást. Ellenőrizd a Dashboardot.")
    try:
        created = PostgresDetails.model_validate_json(response.content)
    except ValidationError:
        raise PostgresCreationError("Hiányos vagy hibás válasz. Ellenőrizd a Dashboardot.") from None

    if created.id == source.id:
        raise PostgresCreationError("A Render nem adott vissza új adatbázis-azonosítót.")
    differences = target_differences(source, created, allow_suffix=True)
    if differences:
        raise PostgresCreationError("Az új példány eltérő mezői: " + ", ".join(differences))
    return created


async def wait_for_postgres(
    settings: MaintenanceSettings,
    created: PostgresDetails,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> PostgresDetails:
    """A létrehozás megismétlése nélkül várd meg az új példány elérhetőségét."""
    if created.id == settings.render_postgres_id:
        raise PostgresCreationError("A forráspéldány nem lehet a visszaállítás célja.")
    expected = build_postgres_payload(created)

    logger.info("Várakozás az új PostgreSQL-példány elérhetőségére.")
    async with asyncio.timeout(POSTGRES_TIMEOUT_SECONDS), render_client(settings, transport) as client:
        while True:
            data = await _get_postgres_data(client, created.id)
            database = PostgresDetails.model_validate(data)
            if database.status == "available":
                if build_postgres_payload(database) != expected:
                    raise PostgresCreationError("Az új példány beállításai időközben megváltoztak.")
                logger.info("Az új PostgreSQL-példány elérhető.")
                return database
            if database.status != "creating":
                raise PostgresCreationError(f"Váratlan adatbázis-állapot: {database.status}.")
            await asyncio.sleep(5)
