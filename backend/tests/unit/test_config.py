import pytest
from pydantic import ValidationError

from nexus.platform.config import Settings


def test_settings_load_environment(monkeypatch):
    monkeypatch.setenv("NEXUS_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://test@localhost:5432/test")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT", "5")
    settings = Settings(_env_file=None)
    assert settings.environment == "test"
    assert settings.db_connect_timeout == 5
    assert "test@" not in repr(settings)


def test_invalid_database_url_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, DATABASE_URL="sqlite:///test.db")


def test_production_requires_password():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            NEXUS_ENV="production",
            DATABASE_URL="postgresql+psycopg://test@localhost:5432/test",
        )


def test_production_requires_explicit_signing_secret():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            NEXUS_ENV="production",
            DATABASE_URL="postgresql+psycopg://test:password@localhost:5432/test",
        )
