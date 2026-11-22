"""A tárolt feladatok terheléselemzésének HTTP-végpontja."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.schemas.planning import PlanningRequest, PlanningResponse
from backend.services.planning import WorkloadAnalysis
from backend.services.planning_service import PlanningService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/planning", tags=["Terheléstervezés"])


@router.post("/analyze", response_model=PlanningResponse)
def analyze_planning(
    data: PlanningRequest,
    session: Annotated[Session, Depends(get_session)],
) -> WorkloadAnalysis:
    """Elemezd a tárolt feladatokat a megadott kapacitással és kezdőnappal."""
    try:
        result = PlanningService(session).analyze(
            daily_capacity_hours=data.daily_capacity_hours,
            reference_date=data.reference_date,
        )
    except SQLAlchemyError as error:
        logger.error("Terheléselemzés sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A terheléselemzés jelenleg nem elérhető.") from None
    logger.info("Terheléselemzés kész, befejezetlen feladatok: %s", len(result.ordered_tasks))
    return result
