"""A karbantartó program parancssori indítása."""

import argparse
import asyncio
import logging

import httpx
from pydantic import ValidationError

from maintenance.config import MaintenanceSettings
from maintenance.scheduler import check_once, watch

logger = logging.getLogger("maintenance")


def main() -> int:
    """Töltsd be a beállításokat, majd kérdezd le a Render állapotát."""
    parser = argparse.ArgumentParser(description="Render PostgreSQL állapotellenőrzése")
    parser.add_argument("--watch", action="store_true", help="Ismétlés a beállított időközönként")
    args = parser.parse_args()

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
        if args.watch:
            asyncio.run(watch(settings))
        else:
            asyncio.run(check_once(settings))
    except KeyboardInterrupt:
        logger.info("Állapotellenőrzés leállítva.")
        return 0
    except BlockingIOError:
        logger.error("Ebben a projektben már fut egy időzített ellenőrzés.")
        return 1
    except OSError:
        logger.error("A karbantartó zárolási fájlja nem kezelhető.")
        return 1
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

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
