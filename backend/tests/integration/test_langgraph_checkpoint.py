import os
from decimal import Decimal
from uuid import uuid4

import pytest

from nexus.ai.types import ModelResult, TokenUsage
from nexus.orchestration.assistant import ConversationalAssistant, build_assistant_graph
from nexus.orchestration.persistence import postgres_checkpointer
from nexus.platform.config import Settings

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="requires dedicated TEST_DATABASE_URL"
)


class ContextEchoService:
    def complete(self, messages, output_schema=None):
        remembered = [item["content"] for item in messages if item["role"] == "user"]
        return ModelResult(
            content=" | ".join(remembered),
            model="integration-fake",
            provider="mock",
            usage=TokenUsage(1, 1),
            estimated_cost=Decimal("0"),
        )


def test_postgres_checkpointer_preserves_conversation_between_calls():
    settings = Settings(_env_file=None, NEXUS_ENV="test", DATABASE_URL=TEST_DATABASE_URL)
    thread_id = f"integration-{uuid4()}"
    with postgres_checkpointer(settings) as saver:
        assistant = ConversationalAssistant(build_assistant_graph(ContextEchoService(), saver))
        try:
            assistant.invoke("remember cedar", thread_id)
            result = assistant.invoke("what was it?", thread_id)
            assert result["messages"][-1].content == "remember cedar | what was it?"
        finally:
            saver.delete_thread(thread_id)
