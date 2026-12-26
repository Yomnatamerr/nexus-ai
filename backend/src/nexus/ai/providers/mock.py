from collections import deque
from typing import Any

from pydantic import BaseModel

from nexus.ai.errors import InvalidModelResponse
from nexus.ai.providers.base import ProviderReply
from nexus.ai.types import TokenUsage


class MockProvider:
    """Deterministic adapter for tests and local development."""

    def __init__(self, responses: list[Any] | None = None, usage: TokenUsage | None = None):
        self.responses = deque(responses or ["mock response"])
        self.usage = usage or TokenUsage(1, 1)
        self.calls: list[list[dict[str, str]]] = []

    def complete(
        self, messages: list[dict[str, str]], output_schema: type[BaseModel] | None = None
    ) -> ProviderReply:
        self.calls.append(messages)
        value = self.responses[0] if len(self.responses) == 1 else self.responses.popleft()
        if output_schema and not isinstance(value, output_schema):
            try:
                value = output_schema.model_validate(value)
            except Exception:
                raise InvalidModelResponse(
                    "The mock response does not match the requested schema"
                ) from None
        return ProviderReply(content=value, usage=self.usage)
