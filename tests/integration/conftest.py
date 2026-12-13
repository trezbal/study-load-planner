"""A tesztek a helyi backend konfigurációjától függetlenül fussanak."""

import pytest

from backend.config import Settings, get_settings


@pytest.fixture(autouse=True)
def isolated_backend_settings(monkeypatch):
    """A valódi .env helyett csak tesztbeállításokat olvasson a backend."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("MAINTENANCE_MODE", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
