"""A karbantartó program parancssori indítása."""

import argparse
import asyncio
from datetime import datetime
import logging
from pathlib import Path

import httpx
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from maintenance.backup import BackupError, backup_render, load_backup
from maintenance.config import BackupSettings, MaintenanceSettings, ServiceSettings
from maintenance.deletion import DeletionError
from maintenance.local_restore import verify_locally
from maintenance.preflight import preflight
from maintenance.providers.connections import ConnectionInfoError
from maintenance.providers.render import PostgresCreationError
from maintenance.providers.service import Action, ServiceError, maintenance_mode
from maintenance.recovery import find_target
from maintenance.scheduler import check_once, execute_swap, watch
from maintenance.state import StateError, Step, open_run, read_state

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


def run_service(settings: ServiceSettings, action: Action) -> int:
    """A hibákból csak a titokmentes összefoglalót írjuk ki."""
    try:
        if action == "off":
            state = read_state()
            if state and state.step not in (Step.DONE, Step.UNLOCKING):
                raise ServiceError("A csere még nincs ellenőrizve. Az írástiltás nem oldható fel.")
        enabled = asyncio.run(maintenance_mode(settings, action))
    except (ServiceError, StateError) as error:
        logger.error("%s", error)
    except OSError:
        logger.error("A csere állapota nem olvasható.")
    except httpx.HTTPStatusError as error:
        logger.error("HTTP %s. Ellenőrizd a szolgáltatást és a kulcs jogosultságait.",
                     error.response.status_code)
    except (httpx.RequestError, TimeoutError, KeyboardInterrupt):
        logger.error("A felhős ellenőrzés megszakadt vagy túllépte az időkorlátot.")
    except ValueError:
        logger.error("Érvénytelen válasz érkezett a felhős ellenőrzéskor.")
    else:
        logger.info("A futó backend írástiltása: %s.", "bekapcsolva" if enabled else "kikapcsolva")
        return 0
    if action != "status":
        logger.warning("Újabb kapcsolás előtt ellenőrizd a Renderen a MAINTENANCE_MODE értékét "
                       "és a legutóbbi telepítést.")
    return 1


def forbidden_hint(request: httpx.Request) -> str:
    """Csak a művelet nevét és a szükséges jogot adjuk vissza, a kérés adatait nem."""
    if request.url.host != "api.render.com":
        if request.url.path == "/health/db":
            return "A backend elutasította a /health/db ellenőrzést. Ellenőrizd a backend hozzáférését."
        return "A backend elutasította a kérést. Ellenőrizd a backend hozzáférését."

    if request.method == "GET":
        match request.url.path.strip("/").split("/"):
            case ["v1", "postgres", _, "connection-info"]:
                return ("A kapcsolati adatok lekéréséhez ellenőrizd a "
                        "Postgres credentials and connection details → Read jogosultságot.")
            case ["v1", "postgres"] | ["v1", "postgres", _]:
                return "Az adatbázisok lekéréséhez ellenőrizd a Postgres instances → Read jogosultságot."
            case ["v1", "services", _, "deploys", *_]:
                return "A telepítések lekéréséhez ellenőrizd a Deployment information → Read jogosultságot."
            case ["v1", "services", _]:
                return "A backend beállításaihoz ellenőrizd a Web and private services → Read jogosultságot."
    return "Ellenőrizd a Render API-kulcs munkaterületét és jogosultságait."


def run_swap_command(args: argparse.Namespace) -> int:
    """A hibákból ne kerüljön a konzolra kapcsolati cím vagy választest."""
    try:
        settings = ServiceSettings.model_validate({})
        if args.preflight:
            asyncio.run(preflight(settings))
        elif args.check_target:
            with open_run(settings) as run:
                target = asyncio.run(find_target(run))
                logger.info("A célpéldány ellenőrzése sikerült. Állapot: %s.", target.status)
        else:
            asyncio.run(execute_swap(
                settings, args.approve_delete, when=args.swap_at, resume=args.resume,
            ))
    except (BackupError, ConnectionInfoError, DeletionError, PostgresCreationError,
            ServiceError, StateError) as error:
        logger.error("%s", error)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 403:
            logger.error("HTTP 403. %s", forbidden_hint(error.request))
        else:
            logger.error("HTTP %s. Ellenőrizd a jogosultságokat és a kvótát.", error.response.status_code)
    except (httpx.RequestError, TimeoutError, KeyboardInterrupt):
        logger.error("A művelet megszakadt vagy túllépte az időkorlátot.")
    except BlockingIOError:
        logger.error("Már fut időzített ellenőrzés ebben a projektben.")
    except OSError:
        logger.error("A helyi mentés vagy állapotfájl nem kezelhető.")
    except SQLAlchemyError:
        logger.error("Az adatbázis-művelet sikertelen. Ellenőrizd a külső hozzáférést.")
    except ValueError:
        logger.error("Hibás Render-beállítás vagy érvénytelen szolgáltatói válasz.")
    else:
        return 0
    if not (args.preflight or args.check_target):
        logger.warning("Ellenőrizd a --state kimenetét és a Rendert, mielőtt folytatod.")
    return 1


def main() -> int:
    """Alapértelmezésben csak egyszer kérdezd le a Render állapotát."""
    parser = argparse.ArgumentParser(description="Render PostgreSQL karbantartása", allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--state", action="store_true", help="A helyi csere állapota felhős hívás nélkül")
    mode.add_argument("--db-info", action="store_true", help="A Render-adatbázis jellemzőinek lekérdezése")
    mode.add_argument("--watch", action="store_true", help="Időzített állapotellenőrzés")
    mode.add_argument("--preflight", action="store_true", help="Csere előtti ellenőrzés felhős írás nélkül")
    mode.add_argument("--check-target", action="store_true", help="A mentett csere céljának ellenőrzése csak olvasással")
    mode.add_argument("--swap", action="store_true", help="Azonnali tervezett csere a forrás törlésével")
    mode.add_argument("--swap-at", type=datetime.fromisoformat, metavar="IDŐPONT",
                      help="Egyszeri csere a forrás törlésével, ISO 8601 időpont időzónával")
    mode.add_argument("--resume", action="store_true", help="A mentett csere folytatása")
    parser.add_argument("--approve-delete", metavar="FORRÁS", help="Engedély a megadott forrás törlésére")
    parser.add_argument("--permissions-checked", action="store_true",
                        help="A Render írási és telepítési jogait ellenőriztem")
    mode.add_argument("--backup", action="store_true", help="Mentés és helyi próbavisszaállítás")
    mode.add_argument("--test-restore", type=Path, metavar="FÁJL", help="Mentés helyi próbája")
    mode.add_argument("--maintenance", choices=("status", "on", "off"),
                      help="A felhős backend írástiltásának lekérdezése vagy kapcsolása")
    args = parser.parse_args()
    swapping = args.swap or args.swap_at is not None or args.resume
    if swapping and not (args.approve_delete and args.permissions_checked):
        parser.error("A cseréhez --approve-delete FORRÁS és --permissions-checked szükséges.")
    if not swapping and (args.approve_delete is not None or args.permissions_checked):
        parser.error("Engedélyt csak --swap, --swap-at vagy --resume mellé adj meg.")

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if swapping or args.preflight or args.check_target:
        return run_swap_command(args)

    if args.state:
        try:
            state = read_state()
        except (OSError, StateError):
            logger.error("A helyi csereállapot nem olvasható. Ne indíts új cserét.")
            return 1
        if state is None:
            logger.info("Még nincs mentett példánycsere.")
        else:
            logger.info("Csere: %s | Lépés: %s | Mentve: %s", state.run_id, state.step, state.updated_at)
        return 0

    if args.backup or args.test_restore is not None:
        return run_backup(args.test_restore)

    try:
        # A beállításokat a környezet és a .env.render adja, kézi felülírás nélkül.
        if args.maintenance:
            return run_service(ServiceSettings.model_validate({}), args.maintenance)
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
            asyncio.run(check_once(settings, details=args.db_info))
    except KeyboardInterrupt:
        logger.info("Állapotellenőrzés leállítva.")
        return 0
    except BlockingIOError:
        logger.error("Ebben a projektben már fut egy időzített ellenőrzés.")
        return 1
    except StateError as error:
        logger.error("%s", error)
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
