"""A két alkalmazástábla mentése, visszaállítása és tartalmi ellenőrzése."""

from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError
from sqlalchemy import Engine, create_engine, insert, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database import Base
from backend.maintenance import wait_for_writes
from backend.models.subject import Subject
from backend.models.task import Task, TaskType
from backend.schemas.planning import PlanningRequest, PlanningResponse
from backend.schemas.subject import SubjectRead
from backend.services.planning_service import PlanningService
from maintenance.config import BackupSettings, MaintenanceSettings
from maintenance.providers.connections import ConnectionInfoError, PostgresConnections, restore_url
from maintenance.providers.render import PostgresDetails

BACKUP_DIR = Path(__file__).resolve().parents[1] / "backups"


class BackupError(Exception):
    """Titkok és rekordadatok nélkül megjeleníthető karbantartási hiba."""


class SavedTask(BaseModel):
    """A tasks tábla tárolt mezői, az API-ban hozzáadott tantárgynév nélkül."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    subject_id: int
    title: str
    task_type: TaskType
    deadline: date
    remaining_hours: Decimal
    importance: int
    is_completed: bool


class Contents(BaseModel):
    """Az azonosító szerint rendezett rekordok és az ellenőrző számítás."""

    subjects: list[SubjectRead]
    tasks: list[SavedTask]
    analysis: PlanningResponse


class Backup(BaseModel):
    """A visszaállításhoz szükséges adatok és a mentés eredete."""

    version: Literal[1]
    source_id: str
    created_at: AwareDatetime
    planning: PlanningRequest
    contents: Contents


def read_contents(session: Session, planning: PlanningRequest) -> Contents:
    """Ugyanazt a lekérdezést és terhelésszámítást használd mindkét oldalon."""
    subjects = session.scalars(select(Subject).order_by(Subject.id))
    saved_subjects = [SubjectRead.model_validate(row) for row in subjects]
    tasks = session.scalars(select(Task).order_by(Task.id))
    saved_tasks = [SavedTask.model_validate(row) for row in tasks]
    subject_ids = {row.id for row in saved_subjects}
    if any(task.subject_id not in subject_ids for task in saved_tasks):
        raise BackupError("Egy feladat nem létező tantárgyhoz tartozik.")

    analysis = PlanningService(session).analyze(
        planning.daily_capacity_hours, planning.reference_date
    )
    return Contents(
        subjects=saved_subjects,
        tasks=saved_tasks,
        analysis=PlanningResponse.model_validate(analysis),
    )


def render_source_url(settings: BackupSettings) -> URL:
    """Ellenőrizd a forrást, és a Render alapértelmezett címéhez is használj TLS-t."""
    try:
        url = make_url(settings.database_url.get_secret_value().strip())
    except (ArgumentError, ValueError):
        raise BackupError("A DATABASE_URL formátuma hibás.") from None

    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    elif url.drivername != "postgresql+psycopg":
        raise BackupError("A DATABASE_URL eleje postgresql+psycopg:// legyen.")

    if "host" in url.query or "hostaddr" in url.query:
        raise BackupError("A DATABASE_URL ne tartalmazzon külön host vagy hostaddr paramétert.")
    if not url.host or not url.host.lower().endswith(".render.com"):
        raise BackupError(
            "A DATABASE_URL nem a Render teljes külső címe. Használd az External Database URL-t. "
            "A terminálban beállított DATABASE_URL felülírhatja a .env.render értékét."
        )
    if url.host.lower().split(".")[0] != settings.render_postgres_id:
        raise BackupError(
            "A DATABASE_URL gépnevének első része eltér a RENDER_POSTGRES_ID értékétől. "
            "Ellenőrizd, hogy mindkét adat ugyanahhoz a példányhoz tartozik-e."
        )
    if "sslmode" not in url.query:
        url = url.update_query_dict({"sslmode": "require"})
    elif url.query["sslmode"] not in {"require", "verify-ca", "verify-full"}:
        raise BackupError("A DATABASE_URL TLS-beállítása hibás. Használj sslmode=require értéket.")
    return url


def render_engine(url: URL) -> Engine:
    """A mentés és a visszatöltés azonos időkorlátokat használ."""
    return create_engine(
        url,
        hide_parameters=True,
        connect_args={"connect_timeout": 10, "options": "-c statement_timeout=30000"},
    )


def backup_render(settings: BackupSettings) -> Path:
    """A kiválasztott Render-adatbázisból csak olvasó tranzakcióval ments."""
    source = render_engine(render_source_url(settings))
    try:
        return create_backup(source, settings.render_postgres_id)
    finally:
        source.dispose()


def create_backup(source: Engine, source_id: str, directory: Path = BACKUP_DIR) -> Path:
    """Készíts külön mentést úgy, hogy a korábbi fájlok megmaradjanak."""
    if source.dialect.name == "postgresql":
        # A mentés pillanatképe csak a függőben lévő írások után jöjjön létre.
        try:
            wait_for_writes(source)
        except SQLAlchemyError:
            raise BackupError(
                "A mentés leállt. Nem sikerült ellenőrizni az írások befejezését. "
                "Ellenőrizd az adatbázis-kapcsolatot és a folyamatban lévő írásokat."
            ) from None
    created_at = datetime.now(UTC)
    planning = PlanningRequest(
        reference_date=created_at.date(), daily_capacity_hours=Decimal(2)
    )
    with Session(source) as session:
        if source.dialect.name == "postgresql":
            # Minden SELECT ugyanazt az állapotot lássa párhuzamos módosításkor is.
            session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        backup = Backup(
            version=1,
            source_id=source_id,
            created_at=created_at,
            planning=planning,
            contents=read_contents(session, planning),
        )

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=created_at.strftime("%Y%m%dT%H%M%SZ-"), dir=directory))
    path = folder / "backup.json"
    data = backup.model_dump_json(indent=2).encode("utf-8")
    path.write_bytes(data)
    path.with_suffix(".sha256").write_text(sha256(data).hexdigest(), encoding="ascii")
    return path


def read_verified_backup(path: Path) -> tuple[Backup, str]:
    """A hiányos vagy sérült mentést még az adatbázis módosítása előtt utasítsd el."""
    try:
        data = path.read_bytes()
        checksum = path.with_suffix(".sha256").read_text(encoding="ascii").strip()
        if sha256(data).hexdigest() != checksum:
            raise BackupError("A mentés ellenőrzőösszege hibás.")
        return Backup.model_validate_json(data), checksum
    except (OSError, UnicodeError, ValidationError):
        raise BackupError("A mentés hiányos, olvashatatlan vagy hibás formátumú.") from None


def load_backup(path: Path) -> Backup:
    backup, _ = read_verified_backup(path)
    return backup


def checked_restore_inputs(
    settings: MaintenanceSettings,
    target: PostgresDetails,
    connections: PostgresConnections,
    path: Path,
) -> tuple[Backup, URL]:
    """A visszatöltés és a próbaírás előtt is ellenőrizd a mentést és a célcímet."""
    backup = load_backup(path)
    if backup.source_id != settings.render_postgres_id:
        raise BackupError("A mentés másik forrásadatbázisból származik.")

    try:
        url = restore_url(settings, target, connections)
    except ConnectionInfoError as error:
        raise BackupError(str(error)) from None

    return backup, url


def restore_render(
    settings: MaintenanceSettings,
    target: PostgresDetails,
    connections: PostgresConnections,
    path: Path,
    *,
    resume: bool = False,
) -> None:
    """Csak a beállított forrás ellenőrzött mentését töltsd az új Render-példányba."""
    backup, url = checked_restore_inputs(settings, target, connections, path)
    engine = render_engine(url)
    try:
        restore_backup(engine, backup, resume=resume)
    except (SQLAlchemyError, ValidationError):
        raise BackupError("Az új Render-adatbázis visszaállítása sikertelen.") from None
    finally:
        engine.dispose()


def restore_backup(target: Engine, backup: Backup, *, resume: bool = False) -> None:
    """Üres célba tölts, és csak egyező tartalom és számítás esetén véglegesíts."""
    with Session(target) as session, session.begin():
        Base.metadata.create_all(
            session.connection(), tables=[Subject.__table__, Task.__table__]
        )
        for model in (Subject, Task):
            if session.scalar(select(model.id).limit(1)) is not None:
                # A commit sikerülhetett még a helyi állapot mentése előtt.
                if resume and read_contents(session, backup.planning) == backup.contents:
                    return
                raise BackupError("A célban már vannak adatok. A visszaállítás leállt.")

        contents = backup.contents
        if contents.subjects:
            session.execute(insert(Subject), [row.model_dump() for row in contents.subjects])
        if contents.tasks:
            session.execute(insert(Task), [row.model_dump() for row in contents.tasks])

        if read_contents(session, backup.planning) != contents:
            raise BackupError("A visszaállított adatok vagy a terhelésszámítás eltérnek.")

        if target.dialect.name == "postgresql":
            # Explicit ID-k beszúrásakor a PostgreSQL számlálói nem lépnek előre.
            for table, rows in (("subjects", contents.subjects), ("tasks", contents.tasks)):
                next_id = max((row.id for row in rows), default=0) + 1
                session.execute(
                    text("SELECT setval(pg_get_serial_sequence(:table, 'id'), :next_id, false)"),
                    {"table": table, "next_id": next_id},
                )


def probe_write(target: Engine, backup: Backup) -> None:
    """Próbáld ki az írást és az azonosítóképzést a próbarekordok megtartása nélkül."""
    with Session(target) as session:
        subject = Subject(name="Próbatantárgy")
        task = Task(
            subject=subject, title="Próbafeladat", task_type=TaskType.EXAM,
            deadline=backup.planning.reference_date, remaining_hours=Decimal(1),
        )
        session.add_all([subject, task])
        session.flush()
        session.refresh(subject)
        session.refresh(task)
        if task.subject_id != subject.id:
            raise BackupError("A próbarekordok kapcsolata hibás.")
        if (
            subject.id <= max((s.id for s in backup.contents.subjects), default=0)
            or task.id <= max((t.id for t in backup.contents.tasks), default=0)
        ):
            raise BackupError("A következő azonosító nem nagyobb a mentetteknél.")
        # A PostgreSQL számlálói előreléphetnek, de a két rekord nem marad meg.
        session.rollback()
