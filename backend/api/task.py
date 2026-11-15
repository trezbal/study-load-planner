"""A feladatok HTTP-végpontjai."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.models.task import Task
from backend.schemas.task import TaskRead
from backend.services.task import list_tasks

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tasks", tags=["Feladatok"])


@router.get("", response_model=list[TaskRead], status_code=200)
def get_tasks(
    session: Annotated[Session, Depends(get_session)],
) -> list[Task]:
    """Listázd a feladatokat; üres táblánál üres listát adj."""
    try:
        return list_tasks(session)
    except SQLAlchemyError as error:
        # A driver teljes hibaüzenete kapcsolati adatot tartalmazhat.
        logger.error("Feladatok lekérdezése sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A feladatok jelenleg nem kérdezhetők le.") from None
