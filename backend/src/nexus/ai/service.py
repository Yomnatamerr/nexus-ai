import logging
import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from nexus.ai.errors import (
    AIProviderError,
    InvalidModelResponse,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from nexus.ai.prompts import PromptRegistry
from nexus.ai.providers.base import ChatProvider
from nexus.ai.providers.factory import ProviderFactory
from nexus.ai.types import ModelResult
from nexus.platform.config import Settings

logger = logging.getLogger("nexus.ai")


class AIService:
    def __init__(
        self,
        settings: Settings,
        factory: ProviderFactory | None = None,
        prompts: PromptRegistry | None = None,
        sleeper=time.sleep,
    ):
        self.settings = settings
        self.factory = factory or ProviderFactory(settings)
        self.prompts = prompts or PromptRegistry()
        self.sleeper = sleeper

    def complete(
        self, messages: list[dict[str, str]], output_schema: type[BaseModel] | None = None
    ) -> ModelResult:
        provider = self.factory.create()
        reply = self._invoke(provider, messages, output_schema)
        return self._result(
            reply.content,
            reply.usage,
            self.settings.llm_provider,
            self.settings.llm_model,
            reply.message,
        )

    def complete_messages(
        self, messages: list[BaseMessage], tools: Sequence[BaseTool] | None = None
    ) -> ModelResult:
        """Complete native LangChain messages while preserving tool-call metadata."""
        provider = self.factory.create()
        reply = self._invoke(provider, messages, None, tools)
        return self._result(
            reply.content,
            reply.usage,
            self.settings.llm_provider,
            self.settings.llm_model,
            reply.message,
        )

    def run_prompt(
        self,
        name: str,
        version: int,
        values: dict[str, object],
        output_schema: type[BaseModel] | None = None,
    ) -> ModelResult:
        messages = self.prompts.get(name, version).render(values)
        return self.complete(messages, output_schema)

    def _invoke(
        self,
        provider: ChatProvider,
        messages: list[dict[str, str]] | list[BaseMessage],
        output_schema: type[BaseModel] | None,
        tools: Sequence[BaseTool] | None = None,
    ):
        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                if tools is None:
                    return provider.complete(messages, output_schema)
                return provider.complete(messages, output_schema, tools=tools)
            except (ProviderTimeout, ProviderUnavailable, ProviderRateLimited):
                if attempt >= self.settings.llm_max_retries:
                    logger.warning(
                        "AI provider request exhausted retries",
                        extra={"error_type": "transient_provider_error"},
                    )
                    raise
                self.sleeper(self.settings.llm_retry_backoff_seconds * (2**attempt))
            except AIProviderError:
                logger.warning("AI provider request failed", extra={"error_type": "provider_error"})
                raise
        raise InvalidModelResponse("Model request did not complete")

    def _result(self, content: Any, usage, provider: str, model: str, message=None) -> ModelResult:
        if self.settings.llm_input_cost_per_million is None:
            cost = None
        else:
            cost = (
                Decimal(usage.input_tokens) * self.settings.llm_input_cost_per_million
                + Decimal(usage.output_tokens) * self.settings.llm_output_cost_per_million
            ) / Decimal(1_000_000)
        return ModelResult(
            content=content,
            model=model,
            provider=provider,
            usage=usage,
            estimated_cost=cost,
            message=message,
        )
