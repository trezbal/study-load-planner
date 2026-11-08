"""A tantárgyak HTTP-végpontjai."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.models.subject import Subject
from backend.schemas.subject import SubjectCreate, SubjectRead, SubjectUpdate
from backend.services.subjects import create_subject, list_subjects, update_subject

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


@router.post("", response_model=SubjectRead, status_code=201)
def post_subject(
    data: SubjectCreate,
    session: Annotated[Session, Depends(get_session)],
) -> Subject:
    """Mentsd a validált tantárgyat, és add vissza a kiosztott azonosítót is."""
    try:
        subject = create_subject(session, data)
    except SQLAlchemyError as error:
        logger.error("Tantárgy mentése sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A tantárgy jelenleg nem menthető.") from None
    logger.info("Tantárgy létrehozva, azonosító: %s", subject.id)
    return subject


@router.patch("/{subject_id}", response_model=SubjectRead)
def patch_subject(
    subject_id: Annotated[int, Path(gt=0)],
    data: SubjectUpdate,
    session: Annotated[Session, Depends(get_session)],
) -> Subject:
    """Nevezd át az azonosítóval megadott tantárgyat."""
    try:
        subject = update_subject(session, subject_id, data)
    except SQLAlchemyError as error:
        logger.error("Tantárgy módosítása sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A tantárgy jelenleg nem módosítható.") from None
    if subject is None:
        raise HTTPException(404, "A tantárgy nem található.")
    logger.info("Tantárgy módosítva, azonosító: %s", subject.id)
    return subject
