from collections.abc import Sequence
from typing import Any, Protocol

from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from nexus.ai.types import TokenUsage


class ProviderReply(BaseModel):
    content: Any
    usage: TokenUsage = TokenUsage()
    message: BaseMessage | None = None


class ChatProvider(Protocol):
    def complete(
        self,
        messages: list[dict[str, str]] | list[BaseMessage],
        output_schema: type[BaseModel] | None = None,
        tools: Sequence[BaseTool] | None = None,
    ) -> ProviderReply:
        """Return a completion and preserve native messages, including tool calls."""
