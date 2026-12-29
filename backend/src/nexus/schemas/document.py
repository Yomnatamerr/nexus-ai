from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    file_type: str
    size_bytes: int
    sha256: str
    metadata: dict[str, Any] = Field(validation_alias="metadata_json")
    status: str
    chunk_count: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class DocumentSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2_000)
    document_id: UUID | None = None
    metadata_filters: dict[str, str | int | float | bool] = Field(default_factory=dict)
    limit: int = Field(default=5, ge=1, le=20)


class DocumentSource(BaseModel):
    source_id: str
    document_id: UUID
    filename: str
    page: int | None = None
    relevance: float


class DocumentChunkRead(DocumentSource):
    text: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentSearchResponse(BaseModel):
    results: list[DocumentChunkRead]
