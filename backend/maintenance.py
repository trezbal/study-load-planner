"""Az alkalmazás írásainak tiltása és a folyamatban lévő írások megvárása."""

import logging
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_session

logger = logging.getLogger(__name__)

# Az írók és a mentést végző folyamat ugyanazt a PostgreSQL-zárat használják.
WRITE_LOCK_ID = 4517001


def get_write_session(session: Annotated[Session, Depends(get_session)]) -> Session:
    """Csak engedélyezett íráshoz add tovább a kérés adatbázis-munkamenetét."""
    if get_settings().maintenance_mode:
        raise HTTPException(
            status_code=503,
            detail="Az alkalmazás karbantartás alatt áll. Próbáld újra később.",
            headers={"X-Maintenance-Mode": "true"},
        )

    if session.get_bind().dialect.name == "postgresql":
        try:
            # Az írók egymást nem blokkolják. A commit vagy rollback elengedi a zárat.
            session.execute(
                text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": WRITE_LOCK_ID}
            )
        except SQLAlchemyError as error:
            logger.error("Az írás nem kezdhető meg: %s", type(error).__name__)
            raise HTTPException(503, "Az adatbázis jelenleg nem elérhető.") from None
    return session


WriteSession = Annotated[Session, Depends(get_write_session)]


def wait_for_writes(source: Engine) -> None:
    """A mentés előtt külön tranzakcióban várd meg a már megkezdett írásokat."""
    with source.begin() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        connection.execute(text("SET LOCAL lock_timeout = '15s'"))
        connection.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": WRITE_LOCK_ID}
        )
