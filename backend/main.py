"""FastAPI-alap, külön alkalmazás- és adatbázis-állapotellenőrzéssel."""

from contextlib import asynccontextmanager
import logging
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import get_engine, get_session
from backend.api.subjects import router as subjects_router
from backend.api.task import router as task_router
from backend.api.planning import router as planning_router
from backend.logging_config import configure_logging

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    """Az állapotellenőrzés publikus válasza."""

    status: str
    component: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Szabadítsd fel az adatbáziskapcsolatokat leállításkor."""
    configure_logging()
    logger.info("Backend elindult.")
    if get_settings().maintenance_mode:
        logger.warning("Karbantartási mód aktív. A tantárgyak és a feladatok írása tiltott.")
    yield
    if get_engine.cache_info().currsize:
        get_engine().dispose()
        get_engine.cache_clear()
    get_settings.cache_clear()
    logger.info("Backend leállt.")


app = FastAPI(title="Study Load Planner", version="0.1.0", lifespan=lifespan)
app.include_router(subjects_router)
app.include_router(task_router)
app.include_router(planning_router)


@app.get("/health", response_model=HealthResponse)
def health(response: Response) -> HealthResponse:
    """Ellenőrizd a backend elérhetőségét adatbázis nélkül."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Maintenance-Mode"] = "true" if get_settings().maintenance_mode else "false"
    return HealthResponse(status="ok", component="backend")


@app.get("/health/db", response_model=HealthResponse)
def database_health(
    session: Annotated[Session, Depends(get_session)],
) -> HealthResponse:
    """Valódi adatbázis-lekérdezéssel ellenőrizd a kapcsolatot."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        # A driver hibaüzenete tartalmazhat kapcsolati adatot; nem naplózzuk.
        logger.error("Adatbázis-állapotellenőrzés sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "Az adatbázis jelenleg nem elérhető.") from None
    return HealthResponse(status="ok", component="database")
