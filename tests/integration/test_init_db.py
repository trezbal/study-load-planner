"""Az inicializálás újrafuttathatósága és az adatok megőrzése."""

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from backend.init_db import initialize_database
from backend.models.subject import Subject


def test_initialization_creates_table_and_preserves_existing_data(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'initialization.sqlite'}")
    try:
        assert not inspect(engine).has_table("subjects")
        initialize_database(engine)
        assert inspect(engine).has_table("subjects")

        with Session(engine) as session:
            subject = Subject(name="Programozás")
            session.add(subject)
            session.commit()
            subject_id = subject.id

        initialize_database(engine)

        with Session(engine) as session:
            saved = session.get(Subject, subject_id)
            assert saved is not None
            assert saved.name == "Programozás"
    finally:
        engine.dispose()
