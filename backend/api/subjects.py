"""A tantárgyak HTTP-végpontjai."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.models.subject import Subject
from backend.schemas.subject import SubjectRead
from backend.services.subjects import list_subjects

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/subjects", tags=["Tantárgyak"])


@router.get("", response_model=list[SubjectRead])
def get_subjects(
    session: Annotated[Session, Depends(get_session)],
) -> list[Subject]:
    """Listázd a tantárgyakat név szerint; üres táblánál üres listát adj."""
    try:
        return list_subjects(session)
    except SQLAlchemyError as error:
        # A driver teljes hibaüzenete kapcsolati adatot tartalmazhat.
        logger.error("Tantárgyak lekérdezése sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A tantárgyak jelenleg nem kérdezhetők le.") from None
