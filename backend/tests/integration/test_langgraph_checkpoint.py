import os
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from nexus.ai.types import ModelResult, TokenUsage
from nexus.app import create_app
from nexus.orchestration.assistant import ConversationalAssistant, build_assistant_graph
from nexus.platform.config import Settings
from nexus.platform.errors import NotFoundError
from nexus.services.memory import MemoryService

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="requires dedicated TEST_DATABASE_URL"
)


class ContextEchoService:
    def complete_messages(self, messages, tools=None):
        remembered = [str(item.content) for item in messages if item.type == "human"]
        memory_context = "\n".join(str(item.content) for item in messages if item.type == "system")
        response = " | ".join(remembered) + " | " + memory_context
        return ModelResult(
            content=response,
            model="integration-fake",
            provider="mock",
            usage=TokenUsage(1, 1),
            estimated_cost=Decimal("0"),
            message=AIMessage(content=response),
        )


def test_app_lifespan_reopens_postgres_store_and_checkpointer_with_user_isolation():
    # A separate database is required: LangGraph creates its own checkpoint/store tables.
    settings = Settings(_env_file=None, NEXUS_ENV="development", DATABASE_URL=TEST_DATABASE_URL)
    users = [uuid4(), uuid4()]
    conversations = [uuid4(), uuid4(), uuid4()]
    threads = [uuid4(), uuid4(), uuid4()]
    saved_ids = []

    def build_client():
        app = create_app(settings)
        client = TestClient(app)
        client.__enter__()
        assert app.state.graph_checkpointer is not None
        assert app.state.memory_store is not None
        return client, app

    first_client, first_app = build_client()
    try:
        first_memory = MemoryService(
            first_app.state.memory_store,
            semantic_search=first_app.state.semantic_memory_enabled,
        )
        first_record = first_memory.create(users[0], "semantic", "User likes cedar tea")
        other_record = first_memory.create(users[1], "semantic", "User likes birch tea")
        saved_ids.extend([first_record.id, other_record.id])
        assistant = ConversationalAssistant(
            build_assistant_graph(
                ContextEchoService(),
                first_app.state.graph_checkpointer,
                store=first_app.state.memory_store,
                semantic_search=first_app.state.semantic_memory_enabled,
            )
        )
        assistant.invoke(
            "First private thread",
            str(threads[0]),
            user_id=str(users[0]),
            conversation_id=str(conversations[0]),
        )
        assistant.invoke(
            "Second private thread",
            str(threads[1]),
            user_id=str(users[0]),
            conversation_id=str(conversations[1]),
        )
        assistant.invoke(
            "Other user's thread",
            str(threads[2]),
            user_id=str(users[1]),
            conversation_id=str(conversations[2]),
        )
    finally:
        first_client.__exit__(None, None, None)

    second_client, second_app = build_client()
    try:
        memory = MemoryService(
            second_app.state.memory_store,
            semantic_search=second_app.state.semantic_memory_enabled,
        )
        assert memory.get(users[0], first_record.id, "semantic").content == "User likes cedar tea"
        with pytest.raises(NotFoundError):
            memory.get(users[0], other_record.id, "semantic")
        assistant = ConversationalAssistant(
            build_assistant_graph(
                ContextEchoService(),
                second_app.state.graph_checkpointer,
                store=second_app.state.memory_store,
                semantic_search=second_app.state.semantic_memory_enabled,
            )
        )
        resumed = assistant.invoke(
            "Continue cedar",
            str(threads[0]),
            user_id=str(users[0]),
            conversation_id=str(conversations[0]),
        )
        separate = assistant.invoke(
            "Say hello",
            str(threads[1]),
            user_id=str(users[0]),
            conversation_id=str(conversations[1]),
        )
        other_user = assistant.invoke(
            "Say hello",
            str(threads[2]),
            user_id=str(users[1]),
            conversation_id=str(conversations[2]),
        )
        assert "First private thread" in resumed["messages"][-1].content
        assert "First private thread" not in separate["messages"][-1].content
        assert "cedar tea" in resumed["messages"][-1].content
        assert "cedar tea" not in other_user["messages"][-1].content
    finally:
        # Reuse the live app resources for precise cleanup even when an assertion fails.
        try:
            memory = MemoryService(second_app.state.memory_store)
            for user_id, memory_id in zip(users, saved_ids, strict=True):
                memory.delete(user_id, memory_id, "semantic")
            for thread_id in threads:
                second_app.state.graph_checkpointer.delete_thread(str(thread_id))
        finally:
            second_client.__exit__(None, None, None)
