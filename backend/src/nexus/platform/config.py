import secrets
from decimal import Decimal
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

    llm_provider: Literal["mock", "openai", "anthropic", "google_genai"] = Field(
        default="mock", validation_alias="LLM_PROVIDER"
    )
    llm_model: str = Field(
        default="mock", min_length=1, max_length=200, validation_alias="LLM_MODEL"
    )
    llm_api_key: SecretStr | None = Field(default=None, validation_alias="LLM_API_KEY")
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    google_api_key: SecretStr | None = Field(default=None, validation_alias="GOOGLE_API_KEY")
    llm_temperature: float = Field(default=0.2, ge=0, le=2, validation_alias="LLM_TEMPERATURE")
    llm_max_tokens: int = Field(default=1024, gt=0, le=200_000, validation_alias="LLM_MAX_TOKENS")
    llm_timeout_seconds: float = Field(
        default=30, gt=0, le=300, validation_alias="LLM_TIMEOUT_SECONDS"
    )
    llm_max_retries: int = Field(default=2, ge=0, le=5, validation_alias="LLM_MAX_RETRIES")
    llm_retry_backoff_seconds: float = Field(
        default=0.25, ge=0, le=10, validation_alias="LLM_RETRY_BACKOFF_SECONDS"
    )
    llm_input_cost_per_million: Decimal | None = Field(
        default=None, ge=0, validation_alias="LLM_INPUT_COST_PER_MILLION"
    )
    llm_output_cost_per_million: Decimal | None = Field(
        default=None, ge=0, validation_alias="LLM_OUTPUT_COST_PER_MILLION"
    )
    memory_embedding_api_key: SecretStr | None = Field(
        default=None, validation_alias="MEMORY_EMBEDDING_API_KEY"
    )
    memory_embedding_model: str = Field(
        default="text-embedding-3-small",
        min_length=1,
        max_length=200,
        validation_alias="MEMORY_EMBEDDING_MODEL",
    )
    memory_embedding_dimensions: int = Field(
        default=1536, gt=0, le=20_000, validation_alias="MEMORY_EMBEDDING_DIMENSIONS"
    )
    qdrant_url: str = Field(default="http://localhost:6333", validation_alias="QDRANT_URL")
    qdrant_api_key: SecretStr | None = Field(default=None, validation_alias="QDRANT_API_KEY")
    qdrant_collection: str = Field(
        default="nexus_documents",
        min_length=1,
        max_length=128,
        validation_alias="QDRANT_COLLECTION",
    )
    document_embedding_provider: Literal["openai", "mock"] = Field(
        default="openai", validation_alias="DOCUMENT_EMBEDDING_PROVIDER"
    )
    document_embedding_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("DOCUMENT_EMBEDDING_API_KEY", "OPENAI_API_KEY"),
    )
    document_embedding_model: str = Field(
        default="text-embedding-3-small",
        min_length=1,
        max_length=200,
        validation_alias="DOCUMENT_EMBEDDING_MODEL",
    )
    document_embedding_dimensions: int = Field(
        default=1536, gt=0, le=20_000, validation_alias="DOCUMENT_EMBEDDING_DIMENSIONS"
    )
    document_max_upload_bytes: int = Field(
        default=20 * 1024 * 1024,
        ge=1024,
        le=100 * 1024 * 1024,
        validation_alias="DOCUMENT_MAX_UPLOAD_BYTES",
    )
    document_chunk_size_chars: int = Field(
        default=1200, ge=200, le=10_000, validation_alias="DOCUMENT_CHUNK_SIZE_CHARS"
    )
    document_chunk_overlap_chars: int = Field(
        default=200, ge=0, le=5_000, validation_alias="DOCUMENT_CHUNK_OVERLAP_CHARS"
    )
    document_metadata_max_bytes: int = Field(
        default=8192, ge=128, le=1_000_000, validation_alias="DOCUMENT_METADATA_MAX_BYTES"
    )
    rag_context_max_tokens: int = Field(
        default=2000, ge=0, le=20_000, validation_alias="RAG_CONTEXT_MAX_TOKENS"
    )
    context_window_tokens: int = Field(
        default=8192, ge=1024, le=200_000, validation_alias="CONTEXT_WINDOW_TOKENS"
    )
    context_summary_trigger_tokens: int = Field(
        default=6000, ge=512, le=180_000, validation_alias="CONTEXT_SUMMARY_TRIGGER_TOKENS"
    )
    context_recent_messages: int = Field(
        default=8, ge=2, le=100, validation_alias="CONTEXT_RECENT_MESSAGES"
    )
    memory_context_max_tokens: int = Field(
        default=1000, ge=0, le=20_000, validation_alias="MEMORY_CONTEXT_MAX_TOKENS"
    )
    context_response_reserve_tokens: int = Field(
        default=1024, ge=128, le=100_000, validation_alias="CONTEXT_RESPONSE_RESERVE_TOKENS"
    )
    context_summary_max_tokens: int = Field(
        default=768, ge=64, le=20_000, validation_alias="CONTEXT_SUMMARY_MAX_TOKENS"
    )
    memory_max_records_per_user: int = Field(
        default=500, ge=1, le=100_000, validation_alias="MEMORY_MAX_RECORDS_PER_USER"
    )
    memory_max_metadata_bytes: int = Field(
        default=4096, ge=128, le=1_000_000, validation_alias="MEMORY_MAX_METADATA_BYTES"
    )
    memory_max_content_chars: int = Field(
        default=8000, ge=256, le=50_000, validation_alias="MEMORY_MAX_CONTENT_CHARS"
    )

    @model_validator(mode="after")
    def validate_database_url(self) -> "Settings":
        if (self.llm_input_cost_per_million is None) != (self.llm_output_cost_per_million is None):
            raise ValueError("Configure both LLM input and output cost rates, or neither")
        if self.context_summary_trigger_tokens >= self.context_window_tokens:
            raise ValueError("Context summary trigger must be below the context window")
        if self.document_chunk_overlap_chars >= self.document_chunk_size_chars:
            raise ValueError("Document chunk overlap must be smaller than chunk size")
        if (
            self.context_response_reserve_tokens
            + self.context_summary_max_tokens
            + self.memory_context_max_tokens
            + self.rag_context_max_tokens
            >= self.context_window_tokens
        ):
            raise ValueError(
                "Response, summary, memory and document context budgets must fit the context window"
            )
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
