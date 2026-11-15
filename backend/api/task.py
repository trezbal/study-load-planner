"""A feladatok HTTP-végpontjai."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import get_session
from backend.models.task import Task
from backend.schemas.task import TaskCreate, TaskRead, TaskUpdate
from backend.services.task import (
    SubjectNotFoundError,
    create_task,
    list_tasks,
    update_task,
)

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


@router.post("", response_model=TaskRead, status_code=201)
def post_task(
    data: TaskCreate,
    session: Annotated[Session, Depends(get_session)],
) -> TaskRead:
    """Mentsd a feladatot a megadott tantárgyhoz."""
    try:
        task = create_task(session, data)
        response = TaskRead.model_validate(task)
    except SubjectNotFoundError as error:
        raise HTTPException(404, str(error)) from None
    except SQLAlchemyError as error:
        logger.error("Feladat mentése sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A feladat jelenleg nem menthető.") from None
    logger.info("Feladat létrehozva, azonosító: %s", response.id)
    return response


@router.patch("/{task_id}", response_model=TaskRead)
def patch_task(
    task_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
    data: TaskUpdate,
    session: Annotated[Session, Depends(get_session)],
) -> Task:
    """Módosítsd a feladat készültségét vagy hátralévő munkaidejét."""
    try:
        task = update_task(session, task_id, data)
    except SQLAlchemyError as error:
        logger.error("Feladat módosítása sikertelen: %s", type(error).__name__)
        raise HTTPException(503, "A feladat jelenleg nem módosítható.") from None
    if task is None:
        raise HTTPException(404, "A feladat nem található.")
    logger.info("Feladat módosítva, azonosító: %s", task.id)
    return task
