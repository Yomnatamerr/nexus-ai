from typing import Any, Protocol

from pydantic import BaseModel

from nexus.ai.types import TokenUsage


class ProviderReply(BaseModel):
    content: Any
    usage: TokenUsage = TokenUsage()


class ChatProvider(Protocol):
    def complete(
        self, messages: list[dict[str, str]], output_schema: type[BaseModel] | None = None
    ) -> ProviderReply:
        """Return a completion, raising only safe AIProviderError subclasses."""
