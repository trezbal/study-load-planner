"""A karbantartó program egyszeri, csak olvasó állapotellenőrzése."""

import asyncio
from datetime import UTC
import logging

import httpx
from pydantic import ValidationError

from maintenance.config import MaintenanceSettings
from maintenance.providers.render import get_postgres_status

logger = logging.getLogger("maintenance")


def main() -> int:
    """Töltsd be a beállításokat, majd kérdezd le a Render állapotát."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        # A beállításokat a környezet és a .env.render adja, kézi felülírás nélkül.
        settings = MaintenanceSettings.model_validate({})
    except ValidationError as error:
        for issue in error.errors(include_input=False):
            name = issue["loc"][0].upper()
            logger.error("Hiányzó vagy hibás beállítás: %s", name)
        return 1

    try:
        database = asyncio.run(get_postgres_status(settings))
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        hints = {
            401: "Ellenőrizd a Render API-kulcsot.",
            403: "Ellenőrizd a Postgres instances olvasási jogosultságot.",
            404: "Ellenőrizd az adatbázis azonosítóját és a munkaterületet.",
            429: "Túl sok kérés. Próbáld meg később.",
        }
        logger.error("Render HTTP %s. %s", code, hints.get(code, "Sikertelen lekérdezés."))
        return 1
    except httpx.RequestError:
        logger.error("A Render API nem érhető el vagy a kérés túllépte az időkorlátot.")
        return 1
    except ValueError:
        logger.error("Érvénytelen Render-válasz vagy eltérő adatbázis-azonosító.")
        return 1

    expiry = "nincs megadva"
    if database.expires_at is not None:
        expiry = database.expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    logger.info("Render PostgreSQL állapot: %s | Lejárat: %s", database.status, expiry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
