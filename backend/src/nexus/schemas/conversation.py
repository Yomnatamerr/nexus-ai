from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from nexus.schemas.document import DocumentSource


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime


class ConversationMessageCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=20_000)


class ConversationMessageRead(BaseModel):
    conversation_id: UUID
    response: str
    execution_id: str
    model: str
    sources: list[DocumentSource] = Field(default_factory=list)
