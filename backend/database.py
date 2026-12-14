"""SQLAlchemy-kapcsolat és kérésenként elkülönített munkamenetek."""

from collections.abc import Iterator
from functools import lru_cache
from hashlib import sha256

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from backend.config import get_settings


class Base(DeclarativeBase):
    """A későbbi alkalmazási adatmodellek közös alapja."""


def database_fingerprint(host: str, database: str) -> str:
    """A cél ellenőrzéséhez csak a gépnév és az adatbázis neve szükséges."""
    return sha256(f"{host}/{database}".encode("utf-8")).hexdigest()


@lru_cache
def get_engine() -> Engine:
    """Hozd létre a kapcsolatkezelőt, korlátozott kapcsolódási idővel."""
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )


def get_session() -> Iterator[Session]:
    """Adj munkamenetet; hiba esetén görgess vissza és mindig zárd le."""
    with Session(get_engine()) as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
