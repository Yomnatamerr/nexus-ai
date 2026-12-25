import secrets
from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
    )

    environment: Literal["development", "test", "production"] = Field(
        default="development", validation_alias="NEXUS_ENV"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO", validation_alias="NEXUS_LOG_LEVEL"
    )
    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://nexus@localhost:5432/nexus"),
        validation_alias=AliasChoices("DATABASE_URL", "NEXUS_DATABASE_URL"),
    )
    db_connect_timeout: int = Field(default=3, ge=1, le=30, validation_alias="DB_CONNECT_TIMEOUT")
    jwt_secret: SecretStr = Field(
        default_factory=lambda: SecretStr(secrets.token_urlsafe(48)),
        validation_alias="NEXUS_JWT_SECRET",
    )
    access_token_ttl_seconds: int = Field(
        default=900, ge=60, le=3600, validation_alias="ACCESS_TOKEN_TTL_SECONDS"
    )
    refresh_token_ttl_seconds: int = Field(
        default=2_592_000, ge=300, le=7_776_000, validation_alias="REFRESH_TOKEN_TTL_SECONDS"
    )

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        validation_alias="CORS_ORIGINS",
    )

    @model_validator(mode="after")
    def validate_database_url(self) -> "Settings":
        try:
            url = make_url(self.database_url.get_secret_value())
            valid = url.drivername == "postgresql+psycopg" and bool(url.host and url.database)
        except Exception:
            valid = False
        if not valid:
            raise ValueError("DATABASE_URL must be a postgresql+psycopg URL with host and database")
        if self.environment == "production" and not url.password:
            raise ValueError("Production DATABASE_URL must include a password")
        if self.environment == "production" and (
            "jwt_secret" not in self.model_fields_set
            or len(self.jwt_secret.get_secret_value()) < 32
        ):
            raise ValueError("Production requires NEXUS_JWT_SECRET with at least 32 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
