from decimal import Decimal

import pytest
from pydantic import BaseModel

from nexus.ai.errors import ProviderAuthenticationError, ProviderTimeout
from nexus.ai.prompts import PromptRegistry, PromptTemplate
from nexus.ai.providers.base import ProviderReply
from nexus.ai.providers.factory import ProviderFactory
from nexus.ai.providers.mock import MockProvider
from nexus.ai.service import AIService
from nexus.ai.types import TokenUsage
from nexus.platform.config import Settings


class Summary(BaseModel):
    title: str
    count: int


def test_mock_provider_structured_output_and_cost():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
        LLM_PROVIDER="mock",
        LLM_MODEL="fake-v1",
        LLM_INPUT_COST_PER_MILLION="2",
        LLM_OUTPUT_COST_PER_MILLION="4",
    )
    provider = MockProvider([{"title": "hello", "count": 3}], TokenUsage(100, 50))
    service = AIService(settings, ProviderFactory(settings), sleeper=lambda _: None)
    service.factory.create = lambda: provider
    result = service.complete([{"role": "user", "content": "hi"}], Summary)
    assert result.content == Summary(title="hello", count=3)
    assert result.usage.total_tokens == 150
    assert result.estimated_cost == Decimal("0.0004")


def test_prompt_registry_checks_version_and_variables():
    registry = PromptRegistry(
        [PromptTemplate("greet", 1, "You are helpful", "Say hello to {name}")]
    )
    assert registry.get("greet", 1).render({"name": "Ada"})[1]["content"] == "Say hello to Ada"
    with pytest.raises(Exception, match="variables"):
        registry.get("greet", 1).render({"secret": "never logged"})


def test_transient_provider_errors_are_retried():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
        LLM_PROVIDER="mock",
        LLM_MAX_RETRIES=2,
        LLM_RETRY_BACKOFF_SECONDS=0,
    )

    class Flaky:
        calls = 0

        def complete(self, messages, output_schema=None):
            self.calls += 1
            if self.calls == 1:
                raise ProviderTimeout("safe")
            return ProviderReply(content="ok", usage=TokenUsage(2, 1))

    provider = Flaky()
    service = AIService(settings, sleeper=lambda _: None)
    result = service._invoke(provider, [{"role": "user", "content": "test"}], None)
    assert result.content == "ok"
    assert provider.calls == 2


def test_factory_requires_backend_provider_key():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
        LLM_PROVIDER="openai",
        LLM_MODEL="fake",
    )
    with pytest.raises(ProviderAuthenticationError, match="credentials"):
        ProviderFactory(settings).create()


def test_provider_builder_receives_settings_and_secret_only_server_side():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
        LLM_PROVIDER="openai",
        LLM_MODEL="gpt-test",
        OPENAI_API_KEY="backend-secret",
        LLM_TEMPERATURE="0.7",
        LLM_MAX_TOKENS=88,
        LLM_TIMEOUT_SECONDS=12,
    )
    captured = {}

    class FakeModel:
        def invoke(self, messages):
            return type(
                "Message", (), {"content": "ok", "usage_metadata": {}, "response_metadata": {}}
            )()

    def builder(**kwargs):
        captured.update(kwargs)
        return FakeModel()

    adapter = ProviderFactory(settings, {"openai": builder}).create()
    assert adapter.complete([{"role": "user", "content": "hello"}]).content == "ok"
    assert captured["api_key"] == "backend-secret"
    assert captured["model"] == "gpt-test"
    assert captured["temperature"] == 0.7
    assert captured["max_tokens"] == 88
    assert captured["timeout"] == 12
