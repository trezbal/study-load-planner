"""A hibás mentést adatbázis-kapcsolat nélkül is fel kell ismerni."""

from hashlib import sha256
from unittest.mock import Mock

import pytest
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from maintenance.backup import BackupError, create_backup, load_backup, render_source_url
from maintenance.config import BackupSettings


def source_settings(address: str) -> BackupSettings:
    return BackupSettings(
        _env_file=None, render_postgres_id="dpg-test-a", database_url=SecretStr(address)
    )


def test_render_url_defaults_and_explicit_tls():
    address = "postgresql://user:example@dpg-test-a.frankfurt-postgres.render.com/db"
    url = render_source_url(source_settings(address))
    assert url.drivername == "postgresql+psycopg"
    assert url.query["sslmode"] == "require"
    assert url.password == "example"
    strict_url = render_source_url(source_settings(address + "?sslmode=verify-full"))
    assert strict_url.query["sslmode"] == "verify-full"


@pytest.mark.parametrize(("host", "message"), [
    ("dpg-test-a/db", "External Database URL"),
    ("dpg-other.frankfurt-postgres.render.com/db", "RENDER_POSTGRES_ID"),
    ("dpg-test-a.frankfurt-postgres.render.com/db?sslmode=disable", "sslmode"),
    ("dpg-test-a.frankfurt-postgres.render.com/db?host=other", "host"),
])
def test_wrong_source_is_rejected_without_exposing_credentials(host, message):
    settings = source_settings(f"postgresql+psycopg://user:private-example@{host}")
    with pytest.raises(BackupError, match=message) as error:
        render_source_url(settings)
    assert "private-example" not in str(error.value)


@pytest.mark.parametrize("case", ["missing", "incomplete", "corrupt", "invalid"])
def test_unusable_backup_is_rejected(tmp_path, case):
    path = tmp_path / "backup.json"
    if case != "missing":
        path.write_bytes(b"{}")
    if case in {"corrupt", "invalid"}:
        path.with_suffix(".sha256").write_text(sha256(b"{}").hexdigest())
    if case == "corrupt":
        path.write_bytes(b"changed")

    with pytest.raises(BackupError):
        load_backup(path)


def test_backup_stops_if_pending_writes_do_not_finish(tmp_path, monkeypatch):
    source = Mock()
    source.dialect.name = "postgresql"
    timeout = OperationalError("lock", {}, TimeoutError())
    monkeypatch.setattr("maintenance.backup.wait_for_writes", Mock(side_effect=timeout))

    with pytest.raises(BackupError, match="írások befejezését"):
        create_backup(source, "dpg-test-a", tmp_path)
    assert not list(tmp_path.iterdir())
