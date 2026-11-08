"""A tantárgymentés ellenőrzése valódi, elkülönített adatbázissal."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import Base
from backend.models.subject import Subject
from backend.schemas.subject import SubjectCreate
from backend.services.subjects import create_subject


@pytest.fixture
def engine(tmp_path):
    database = create_engine(f"sqlite:///{tmp_path / 'subject_service.sqlite'}")
    Base.metadata.create_all(database)
    try:
        yield database
    finally:
        database.dispose()


def test_create_subject_returns_id_and_persists_trimmed_name(engine):
    with Session(engine) as session:
        data = SubjectCreate(name="  Programozás  ")
        subject = create_subject(session, data)
        subject_id = subject.id
        assert isinstance(subject_id, int)
        assert subject_id > 0
        assert subject.name == "Programozás"

    with Session(engine) as session:
        saved = session.get(Subject, subject_id)
        assert saved is not None
        assert saved.name == "Programozás"


def test_maximum_length_name_can_be_saved(engine):
    with Session(engine) as session:
        subject = create_subject(session, SubjectCreate(name="a" * 200))
        assert subject.name == "a" * 200
        assert subject.id > 0


def test_failed_save_rolls_back_and_session_can_be_reused(engine):
    with Session(engine) as session:
        session.add(Subject(id=1, name="Meglévő tantárgy"))
        session.commit()

    with Session(engine) as session:
        # A foglalt elsődleges kulcs valódi adatbázishibát idéz elő.
        session.add(Subject(id=1, name="Ütköző azonosító"))
        with pytest.raises(IntegrityError):
            create_subject(session, SubjectCreate(name="Sikertelen mentés"))

        recovered = create_subject(session, SubjectCreate(name="Adatbázisok"))
        assert recovered.id != 1

    with Session(engine) as session:
        names = session.scalars(select(Subject.name).order_by(Subject.id)).all()
        assert names == ["Meglévő tantárgy", "Adatbázisok"]
