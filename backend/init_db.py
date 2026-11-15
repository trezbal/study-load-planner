"""Az alkalmazási táblák létrehozása a konfigurált adatbázisban."""

import sys

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.database import Base, get_engine
from backend.models.subject import Subject
from backend.models.task import Task


def initialize_database(engine: Engine) -> None:
    """Hozd létre a hiányzó tantárgy- és feladattáblát."""
    Base.metadata.create_all(engine, tables=[Subject.__table__, Task.__table__])


def main() -> int:
    """Futtasd az inicializálást a .env szerinti adatbázison."""
    engine = get_engine()
    try:
        initialize_database(engine)
    except SQLAlchemyError:
        print(
            "Az inicializálás sikertelen. Ellenőrizd, hogy a PostgreSQL fut-e, "
            "és a .env kapcsolati beállításai helyesek-e.",
            file=sys.stderr,
        )
        return 1
    finally:
        engine.dispose()
    print("Az inicializálás kész: a subjects és a tasks tábla létezik.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
