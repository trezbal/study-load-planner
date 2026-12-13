"""Próbavisszaállítás saját, ideiglenes PostgreSQL-konténerben."""

from contextlib import contextmanager
from decimal import Decimal
import logging
import os
import secrets
import subprocess
import time
from typing import Iterator

from sqlalchemy import Engine, URL, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.models.subject import Subject
from backend.models.task import Task, TaskType
from maintenance.backup import Backup, BackupError, restore_backup

logger = logging.getLogger(__name__)
IMAGE = "postgres:17.6-bookworm"


def _docker(*args: str, password: str | None = None) -> str:
    """A véletlen próbajelszó ne kerüljön a parancssorba vagy a naplóba."""
    env = os.environ.copy()
    if password is not None:
        env["POSTGRES_PASSWORD"] = password
    try:
        result = subprocess.run(
            ["docker", *args], env=env, capture_output=True, text=True, timeout=90, check=True
        )
    except (OSError, subprocess.SubprocessError):
        raise BackupError("A Docker-művelet sikertelen. Ellenőrizd a Docker működését.") from None
    return result.stdout.strip()


@contextmanager
def temporary_postgres() -> Iterator[Engine]:
    """Csak a most indított konténert állítsd le, a fejlesztői adatbázist ne érintsd."""
    password = secrets.token_urlsafe(32)
    container = _docker(
        "run", "--detach", "--rm", "--publish", "127.0.0.1::5432",
        "--env", "POSTGRES_PASSWORD", IMAGE, password=password,
    )
    try:
        address = _docker("port", container, "5432/tcp")
        host, _, port = address.rpartition(":")
        if host != "127.0.0.1" or not port.isdecimal():
            raise BackupError("A próbakonténer helyi portja nem azonosítható.")
        url = URL.create(
            "postgresql+psycopg", username="postgres", password=password,
            host=host, port=int(port), database="postgres",
        )
        engine = create_engine(url, connect_args={"connect_timeout": 2})
        try:
            deadline = time.monotonic() + 45
            while True:
                try:
                    with engine.connect() as connection:
                        connection.execute(text("SELECT 1"))
                    break
                except OperationalError:
                    if time.monotonic() >= deadline:
                        raise BackupError("A helyi PostgreSQL nem indult el időben.") from None
                    time.sleep(0.5)
            yield engine
        finally:
            engine.dispose()
    finally:
        _docker("stop", container)


def verify_locally(backup: Backup) -> None:
    """Próbáld ki az azonosítóképzést is, a próbarekordok véglegesítése nélkül."""
    logger.info("Próbavisszaállítás indítása külön PostgreSQL-konténerben.")
    with temporary_postgres() as target:
        restore_backup(target, backup)
        with Session(target) as session:
            subject = Subject(name="Próbatantárgy")
            task = Task(
                subject=subject, title="Próbafeladat", task_type=TaskType.EXAM,
                deadline=backup.planning.reference_date, remaining_hours=Decimal(1),
            )
            session.add_all([subject, task])
            session.flush()
            if task.subject_id != subject.id:
                raise BackupError("A próbarekordok kapcsolata hibás.")
            if (
                subject.id <= max((s.id for s in backup.contents.subjects), default=0)
                or task.id <= max((t.id for t in backup.contents.tasks), default=0)
            ):
                raise BackupError("A következő azonosító nem nagyobb a mentetteknél.")
            session.rollback()

    logger.info(
        "A helyi próbavisszaállítás sikerült. %d tantárgy, %d feladat. "
        "Az adatok, kapcsolatok, terhelésszámítás és új azonosítók rendben.",
        len(backup.contents.subjects), len(backup.contents.tasks),
    )
