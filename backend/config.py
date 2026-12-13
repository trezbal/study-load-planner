"""Backend-konfiguráció környezeti változókból és helyi .env fájlból."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Az adatbázis jelszavát a repr sem jeleníti meg."""

    database_url: str = Field(repr=False)
    maintenance_mode: bool = False
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )


@lru_cache
def get_settings() -> Settings:
    """Olvasd be a folyamat konfigurációját."""
    return Settings.model_validate({})
