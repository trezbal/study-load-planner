"""Mentés és próbavisszaállítás két egymástól független tesztadatbázissal."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from backend.init_db import initialize_database
from backend.models.subject import Subject
from backend.models.task import Task, TaskType
from maintenance.backup import BackupError, create_backup, load_backup, restore_backup


def test_backup_restores_current_data_and_checks_planning(tmp_path):
    source = create_engine("sqlite://")
    target = create_engine("sqlite://")
    try:
        initialize_database(source)
        with Session(source) as session:
            subject = Subject(id=4, name="Analízis")
            task = Task(
                id=9, subject=subject, title="Első ZH", task_type=TaskType.EXAM,
                deadline=date(2026, 12, 17), remaining_hours=Decimal("8.00"), importance=3,
            )
            session.add_all([subject, task])
            session.commit()
            task.remaining_hours = Decimal("2.50")
            session.commit()

        backup = load_backup(create_backup(source, "dpg-test", tmp_path))
        assert backup.source_id == "dpg-test"
        assert backup.contents.tasks[0].remaining_hours == Decimal("2.50")

        # Hibás elvárt eredmény esetén a teljes betöltést vissza kell vonni.
        bad = backup.model_copy(deep=True)
        bad.contents.analysis.ordered_tasks.clear()
        bad.contents.analysis.overdue_tasks.clear()
        with pytest.raises(BackupError, match="terhelésszámítás"):
            restore_backup(target, bad)

        restore_backup(target, backup)
        with pytest.raises(BackupError, match="már vannak adatok"):
            restore_backup(target, backup)

        with Session(target) as session:
            restored = session.scalars(select(Task)).one()
            assert (restored.id, restored.subject_id, restored.subject.name) == (9, 4, "Analízis")
            assert restored.deadline == date(2026, 12, 17)
            assert restored.remaining_hours == Decimal("2.50")
            assert restored.task_type == TaskType.EXAM
            assert restored.importance == 3
            assert not restored.is_completed
    finally:
        source.dispose()
        target.dispose()
