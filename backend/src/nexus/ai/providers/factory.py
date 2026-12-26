from collections.abc import Callable
from typing import Any

from nexus.ai.errors import ProviderAuthenticationError
from nexus.ai.providers.base import ChatProvider
from nexus.ai.providers.langchain import LangChainChatProvider
from nexus.platform.config import Settings


class ProviderFactory:
    def __init__(self, settings: Settings, builders: dict[str, Callable[..., Any]] | None = None):
        self.settings = settings
        self.builders = builders or {}

    def create(self) -> ChatProvider:
        provider = self.settings.llm_provider
        if provider == "mock":
            from nexus.ai.providers.mock import MockProvider

            return MockProvider()
        key_field = {
            "openai": "openai_api_key",
            "anthropic": "anthropic_api_key",
            "google_genai": "google_api_key",
        }[provider]
        secret = getattr(self.settings, key_field) or self.settings.llm_api_key
        if secret is None:
            raise ProviderAuthenticationError("Model provider credentials are not configured")
        kwargs = {"model": self.settings.llm_model, "temperature": self.settings.llm_temperature}
        if provider == "openai":
            kwargs.update(
                api_key=secret.get_secret_value(),
                max_tokens=self.settings.llm_max_tokens,
                timeout=self.settings.llm_timeout_seconds,
                max_retries=0,
            )
            module, cls = "langchain_openai", "ChatOpenAI"
        elif provider == "anthropic":
            kwargs.update(
                anthropic_api_key=secret.get_secret_value(),
                max_tokens=self.settings.llm_max_tokens,
                timeout=self.settings.llm_timeout_seconds,
                max_retries=0,
            )
            module, cls = "langchain_anthropic", "ChatAnthropic"
        else:
            kwargs.update(
                api_key=secret.get_secret_value(),
                max_tokens=self.settings.llm_max_tokens,
                request_timeout=self.settings.llm_timeout_seconds,
                retries=0,
            )
            module, cls = "langchain_google_genai", "ChatGoogleGenerativeAI"
        builder = self.builders.get(provider)
        if builder is None:
            try:
                imported = __import__(module, fromlist=[cls])
                builder = getattr(imported, cls)
            except Exception:
                raise ProviderAuthenticationError(
                    "Configured model provider integration is unavailable"
                ) from None
        try:
            return LangChainChatProvider(builder(**kwargs))
        except Exception:
            raise ProviderAuthenticationError("Model provider could not be configured") from None
