"""A helyi karbantartó beállításai a környezetből vagy a .env.render fájlból."""

from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PostgresId = Annotated[str, Field(pattern=r"^dpg-[a-z0-9]+(-[a-z0-9]+)*$")]


class RenderSettings(BaseSettings):
    """A karbantartó műveletek közös konfigurációja."""

    render_postgres_id: PostgresId

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env.render",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )


class BackupSettings(RenderSettings):
    """A mentéshez a PostgreSQL külső kapcsolata szükséges."""

    database_url: SecretStr = Field(repr=False)


class MaintenanceSettings(RenderSettings):
    """A Render adatbázis állapotának lekérdezéséhez szükséges adatok."""

    render_api_key: SecretStr = Field(repr=False)
    check_interval_seconds: int = Field(default=3600, gt=0)

    @field_validator("render_api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        """A kulcsot csak a Render tudja hitelesíteni, itt a formátumát nézzük."""
        key = value.get_secret_value()
        if not key or any(char.isspace() for char in key):
            raise ValueError("Az API-kulcs üres vagy szóközt tartalmaz.")
        return value


class ServiceSettings(MaintenanceSettings):
    """Csak a felhős backend karbantartási módjához szükséges további adatok."""

    render_service_id: str = Field(pattern=r"^srv-[a-z0-9]+$")
    render_backend_url: str = Field(pattern=r"^https://[a-z0-9-]+[.]onrender[.]com/?$")
