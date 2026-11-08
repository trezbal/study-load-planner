"""Tantárgyak mentése és visszaolvasása elkülönített tesztadatbázisban."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.database import Base
from backend.models.subject import Subject


def test_subjects_persist_with_generated_ids(tmp_path):
    """Új munkamenetből is visszaolvashatók legyenek a mentett tantárgyak."""
    database_path = tmp_path / "subjects.sqlite"
    engine = create_engine(f"sqlite:///{database_path}")
    try:
        Base.metadata.create_all(engine)

        with Session(engine) as session:
            session.add_all([
                Subject(name="Programozás"),
                Subject(name="Adatbázisok"),
            ])
            session.commit()

        with Session(engine) as session:
            subjects = session.scalars(select(Subject).order_by(Subject.id)).all()

            assert [subject.name for subject in subjects] == [
                "Programozás", "Adatbázisok"
            ]
            assert all(isinstance(subject.id, int) for subject in subjects)
            assert all(subject.id > 0 for subject in subjects)
            assert len({subject.id for subject in subjects}) == 2
    finally:
        engine.dispose()
