"""A karbantartó program parancssori indítása."""

import argparse
import asyncio
import logging
from pathlib import Path

import httpx
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from maintenance.backup import BackupError, backup_render, load_backup
from maintenance.config import BackupSettings, MaintenanceSettings
from maintenance.local_restore import verify_locally
from maintenance.scheduler import check_once, watch

logger = logging.getLogger("maintenance")


def run_backup(path: Path | None) -> int:
    """Meglévő fájl nélkül előbb új mentést készítünk a forrásról."""
    try:
        if path is None:
            path = backup_render(BackupSettings.model_validate({}))
            logger.info("A mentés elkészült: %s", path)
        backup = load_backup(path)
        verify_locally(backup)
    except BackupError as error:
        logger.error("%s", error)
    except ValueError:
        logger.error("Hibás adat vagy beállítás. Ellenőrizd a DATABASE_URL és RENDER_POSTGRES_ID értékét.")
    except SQLAlchemyError:
        logger.error("Adatbázishiba a mentés vagy a helyi visszaállítás közben.")
    except OSError:
        logger.error("A mentési könyvtár vagy fájl nem írható.")
    else:
        return 0
    return 1


def main() -> int:
    """Alapértelmezésben csak egyszer kérdezd le a Render állapotát."""
    parser = argparse.ArgumentParser(description="Render PostgreSQL karbantartása")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="Időzített állapotellenőrzés")
    mode.add_argument("--backup", action="store_true", help="Mentés és helyi próbavisszaállítás")
    mode.add_argument("--test-restore", type=Path, metavar="FÁJL", help="Mentés helyi próbája")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.backup or args.test_restore is not None:
        return run_backup(args.test_restore)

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
