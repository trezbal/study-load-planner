"""Tantárgyak adatbázisba mentése."""
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.models.subject import Subject
from backend.schemas.subject import SubjectCreate


def create_subject(session: Session, data: SubjectCreate) -> Subject:
    """Ments egy tantárgyat, és add vissza az adatbázisból frissített példányt.

    A munkamenetet a hívó biztosítja és zárja le. A bemenetet előzetesen
    a SubjectCreate séma ellenőrzi és normalizálja.
    """
    subject = Subject(name=data.name)
    try:
        session.add(subject)
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise

    session.refresh(subject)
    return subject

def list_subjects(session: Session) -> list[Subject]:
    statement = select(Subject).order_by(Subject.name)
    return list(session.scalars(statement).all())
