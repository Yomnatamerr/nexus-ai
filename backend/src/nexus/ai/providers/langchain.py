from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from nexus.ai.errors import (
    AIProviderError,
    InvalidModelResponse,
    ProviderAuthenticationError,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from nexus.ai.providers.base import ProviderReply
from nexus.ai.types import TokenUsage


class LangChainChatProvider:
    def __init__(self, model: BaseChatModel):
        self._model = model

    def complete(
        self,
        messages: list[dict[str, str]] | list[BaseMessage],
        output_schema: type[BaseModel] | None = None,
        tools: Sequence[BaseTool] | None = None,
    ) -> ProviderReply:
        try:
            if output_schema is None:
                model = self._model.bind_tools(list(tools)) if tools else self._model
                result = model.invoke(messages)
                return ProviderReply(content=result.content, usage=_usage(result), message=result)
            else:
                if tools:
                    raise InvalidModelResponse(
                        "Structured output and tool binding cannot be combined"
                    )
                result = self._model.with_structured_output(output_schema, include_raw=True).invoke(
                    messages
                )
                if result.get("parsing_error") is not None or result.get("parsed") is None:
                    raise InvalidModelResponse("The model returned an invalid structured response")
                content = result["parsed"]
                usage = _usage(result.get("raw"))
            return ProviderReply(content=content, usage=usage)
        except AIProviderError:
            raise
        except Exception as exc:
            raise _safe_error(exc) from None


def _usage(message: Any) -> TokenUsage:
    if not isinstance(message, BaseMessage):
        return TokenUsage()
    metadata = message.usage_metadata or {}
    if metadata:
        return TokenUsage(
            input_tokens=int(metadata.get("input_tokens", 0)),
            output_tokens=int(metadata.get("output_tokens", 0)),
        )
    details = message.response_metadata or {}
    raw = details.get("token_usage") or details.get("usage") or details
    return TokenUsage(
        input_tokens=int(raw.get("prompt_tokens", raw.get("input_tokens", 0)) or 0),
        output_tokens=int(raw.get("completion_tokens", raw.get("output_tokens", 0)) or 0),
    )


def _safe_error(exc: Exception) -> AIProviderError:
    name = type(exc).__name__.lower()
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if isinstance(exc, TimeoutError) or "timeout" in name:
        return ProviderTimeout("Model provider request timed out")
    if status == 401 or "authentication" in name:
        return ProviderAuthenticationError("Model provider rejected its credentials")
    if status == 429 or "ratelimit" in name:
        return ProviderRateLimited("Model provider rate limit reached")
    if (
        status in (408, 409)
        or (isinstance(status, int) and status >= 500)
        or isinstance(exc, ConnectionError)
    ):
        return ProviderUnavailable("Model provider is temporarily unavailable")
    if "structuredoutput" in name or "notimplemented" in name:
        return InvalidModelResponse("This model does not support the requested structured output")
    return ProviderUnavailable("Model provider request failed")
