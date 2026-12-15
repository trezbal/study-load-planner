"""A példánycsere helyi, a Render-adatbázistól független állapota."""

from contextlib import contextmanager
from datetime import UTC, datetime
from enum import StrEnum
import fcntl
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterator, Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from maintenance.backup import read_verified_backup
from maintenance.config import PostgresId, ServiceSettings
from maintenance.providers.render import PostgresDetails, build_postgres_payload, matches_database_name

logger = logging.getLogger(__name__)
STATE_DIR = Path(__file__).resolve().parents[1] / "maintenance_state"


class StateError(Exception):
    """A futás állapota nem igazolható, ezért nem szabad továbblépni."""


class Step(StrEnum):
    """A sorrend egyben a megengedett lépések sorrendje."""

    STARTED = "started"
    LOCKING = "locking"
    LOCKED = "locked"
    BACKED_UP = "backed_up"
    DELETING = "deleting"
    DELETED = "deleted"
    CREATING = "creating"
    CREATED = "created"
    READY = "ready"
    RESTORING = "restoring"
    RESTORED = "restored"
    SWITCHING = "switching"
    SWITCHED = "switched"
    VERIFIED = "verified"
    UNLOCKING = "unlocking"
    DONE = "done"


STEPS = list(Step)


class SwapState(BaseModel):
    """A forrás beállításai törlés után is kellenek. Kapcsolati címet nem mentünk."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    version: Literal[1]
    run_id: UUID
    step: Step
    updated_at: AwareDatetime
    service_id: str = Field(pattern=r"^srv-[a-z0-9]+$")
    source: PostgresDetails
    backup_path: Path | None = None
    backup_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    target_id: PostgresId | None = None
    target_database_name: str | None = Field(default=None, min_length=1, repr=False)

    @property
    def target_db_name(self) -> str:
        """A korábbi állapotfájlokban a célnév mindig megegyezett a forráséval."""
        return self.target_database_name or self.source.database_name

    @property
    def target_name(self) -> str:
        """A név már a létrehozási kérés előtt ismert, és újraindításkor is ugyanaz."""
        return f"planner-{self.run_id.hex}"

    def require_backup_path(self) -> Path:
        if self.backup_path is None:
            raise StateError("A művelethez végső mentés szükséges.")
        return self.backup_path

    @property
    def active_id(self) -> str | None:
        if self.step in (Step.VERIFIED, Step.UNLOCKING, Step.DONE):
            return self.target_id
        if self.step in (Step.STARTED, Step.LOCKING, Step.LOCKED, Step.BACKED_UP):
            return self.source.id
        return None

    @model_validator(mode="after")
    def check_progress(self) -> "SwapState":
        position = STEPS.index(self.step)
        needs_backup = position >= STEPS.index(Step.BACKED_UP)
        needs_target = position >= STEPS.index(Step.CREATED)
        if needs_backup != bool(self.backup_path) or needs_backup != bool(self.backup_sha256):
            raise ValueError("A mentés adatai nem felelnek meg a lépésnek.")
        if needs_target != bool(self.target_id) or self.target_id == self.source.id:
            raise ValueError("Hiányzó vagy hibás célazonosító.")
        if self.target_database_name is not None and (
            not needs_target or not matches_database_name(self.source.database_name, self.target_database_name)
        ):
            raise ValueError("A mentett céladatbázis neve nem megfelelő.")
        if self.source.plan != "free" or self.source.ip_allow_list is None:
            raise ValueError("A forrás beállításai hiányosak vagy nem megfelelőek.")
        return self


def read_state() -> SwapState | None:
    """Sérült állapotfájlból nem indítunk új cserét."""
    try:
        data = (STATE_DIR / "swap.json").read_bytes()
    except FileNotFoundError:
        return None
    try:
        return SwapState.model_validate_json(data, by_name=True, by_alias=False)
    except ValidationError:
        raise StateError("A csere állapotfájlja sérült vagy ismeretlen verziójú.") from None


def _save(state: SwapState) -> None:
    """A korábbi állapotot csak a teljes új fájl kiírása után cseréljük le."""
    with NamedTemporaryFile(dir=STATE_DIR, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(state.model_dump_json(indent=2).encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
            os.replace(temporary, STATE_DIR / "swap.json")
        finally:
            temporary.unlink(missing_ok=True)
    logger.info("Csere: %s | Lépés: %s", state.run_id, state.step)


def _backup_digest(path: Path, source_id: str) -> str:
    backup, digest = read_verified_backup(path)
    if backup.source_id != source_id:
        raise StateError("A mentés másik forráshoz tartozik.")
    return digest


class SwapRun:
    """Egy futás egyszerre pontosan egy lépéssel haladhat előre."""

    def __init__(self, settings: ServiceSettings, state: SwapState):
        self.settings = settings
        self.state = state
        self.closed = False

    def check_open(self) -> None:
        if self.closed:
            raise StateError("A futás zárolása már véget ért.")
        if self.state.backup_path and self.state.step != Step.DONE:
            if _backup_digest(self.state.backup_path, self.state.source.id) != self.state.backup_sha256:
                raise StateError("A végső mentés megváltozott a rögzítés óta.")

    def advance(
        self, step: Step, *, backup_path: Path | None = None, target_id: str | None = None,
        target_database_name: str | None = None,
    ) -> None:
        self.check_open()
        if STEPS.index(step) != STEPS.index(self.state.step) + 1:
            raise StateError("A csere lépése nem ismételhető és nem ugorható át.")
        data = self.state.model_dump()
        if step == Step.BACKED_UP:
            if backup_path is None:
                raise StateError("A végső mentés elérési útja hiányzik.")
            data["backup_path"] = backup_path.resolve()
            data["backup_sha256"] = _backup_digest(backup_path, self.state.source.id)
        if step == Step.CREATED:
            data["target_id"] = target_id
            data["target_database_name"] = target_database_name or self.state.source.database_name
        data.update(step=step, updated_at=datetime.now(UTC))
        try:
            next_state = SwapState.model_validate(data, by_name=True, by_alias=False)
        except ValidationError:
            raise StateError("A következő lépés adatai hiányosak vagy hibásak.") from None
        _save(next_state)
        self.state = next_state


@contextmanager
def open_run(settings: ServiceSettings, source: PostgresDetails | None = None) -> Iterator[SwapRun]:
    """Forrással új futást indít, nélküle a meglévőt nyitja meg folytatáshoz."""
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE_DIR / "swap.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StateError("Már fut egy példánycsere.") from None
        state = read_state()
        if state and state.service_id != settings.render_service_id:
            raise StateError("A beállított szolgáltatás eltér a mentett futástól.")
        if source is not None:
            if state and (state.step != Step.DONE or state.active_id != source.id):
                raise StateError("Befejezetlen csere vagy már lecserélt forrás.")
            if source.id != settings.render_postgres_id or source.status != "available":
                raise StateError("A beállított forrás nem azonosítható vagy nem elérhető.")
            build_postgres_payload(source)
            state = SwapState(
                version=1, run_id=uuid4(), step=Step.STARTED, updated_at=datetime.now(UTC),
                source=source, service_id=settings.render_service_id,
            )
            _save(state)
        elif state is None:
            raise StateError("Nincs folytatható példánycsere.")
        elif settings.render_postgres_id not in (state.source.id, state.active_id):
            raise StateError("A beállított adatbázis eltér a mentett futástól.")
        run = SwapRun(settings, state)
        run.check_open()
        try:
            yield run
        finally:
            run.closed = True
