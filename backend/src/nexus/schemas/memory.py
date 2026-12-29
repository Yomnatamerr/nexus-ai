from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from nexus.services.memory import MemoryKind


class MemoryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    kind: MemoryKind
    content: str = Field(min_length=1, max_length=50_000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    content: str | None = Field(default=None, min_length=1, max_length=50_000)
    metadata: dict[str, Any] | None = None


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: MemoryKind
    content: str
    metadata: dict[str, Any]
    created_at: str
    updated_at: str
    relevance: float | None = None


class MemorySearchQuery(BaseModel):
    query: str | None = Field(default=None, min_length=1, max_length=2_000)
    kind: MemoryKind | None = None
    limit: int = Field(default=10, ge=1, le=50)
