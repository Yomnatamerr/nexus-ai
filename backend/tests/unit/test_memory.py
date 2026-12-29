from uuid import uuid4

import pytest
from langchain_core.embeddings import Embeddings
from langgraph.store.memory import InMemoryStore

from nexus.platform.errors import MemoryPayloadLimitExceeded, MemoryQuotaExceeded, NotFoundError
from nexus.services.memory import MemoryService


class TopicEmbeddings(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        words = set(text.lower().split())
        if words & {"python", "code", "programming"}:
            return [1.0, 0.0, 0.0, 0.0]
        if words & {"travel", "trip", "kyoto"}:
            return [0.0, 1.0, 0.0, 0.0]
        if words & {"concise", "brief", "short"}:
            return [0.0, 0.0, 1.0, 0.0]
        return [0.0, 0.0, 0.0, 1.0]


@pytest.fixture
def memory_store():
    return InMemoryStore(index={"dims": 4, "embed": TopicEmbeddings(), "fields": ["content"]})


def test_memory_crud_is_namespaced_by_user(memory_store):
    first_user = uuid4()
    second_user = uuid4()
    memories = MemoryService(memory_store, semantic_search=True)
    created = memories.create(first_user, "preference", "Prefers concise code examples")

    updated = memories.update(first_user, created.id, "preference", content="Prefers brief code")

    assert updated.content == "Prefers brief code"
    with pytest.raises(NotFoundError):
        memories.get(second_user, created.id, "preference")
    memories.delete(first_user, created.id, "preference")
    with pytest.raises(NotFoundError):
        memories.get(first_user, created.id, "preference")


def test_semantic_retrieval_returns_relevant_memory_across_memory_kinds(memory_store):
    user_id = uuid4()
    memories = MemoryService(memory_store, semantic_search=True)
    memories.create(user_id, "semantic", "Python programming expertise")
    memories.create(user_id, "episodic", "Recent trip to Kyoto")
    memories.create(user_id, "preference", "Prefers concise code examples")

    context = memories.build_context(user_id, "Help with Python code", max_chars=200, limit=3)

    assert "Python programming expertise" in context
    assert "Prefers concise code examples" in context
    assert "Recent trip to Kyoto" not in context


def test_context_is_bounded_and_empty_query_does_not_dump_memories(memory_store):
    user_id = uuid4()
    memories = MemoryService(memory_store, semantic_search=False)
    memories.create(user_id, "semantic", "Python code " * 100)

    assert memories.build_context(user_id, "", max_chars=20) == ""
    assert len(memories.build_context(user_id, "Python", max_chars=40)) <= 40


def test_memory_namespaces_distinguish_users_conversations_are_not_namespaces(memory_store):
    first_user = uuid4()
    second_user = uuid4()
    memories = MemoryService(memory_store, semantic_search=True)
    memories.create(first_user, "episodic", "remember my project code")
    memories.create(second_user, "episodic", "remember their project code")

    first_results = memories.search(first_user, query="project code", kind="episodic")
    second_results = memories.search(second_user, query="project code", kind="episodic")

    assert [item.content for item in first_results] == ["remember my project code"]
    assert [item.content for item in second_results] == ["remember their project code"]


def test_memory_limits_are_enforced_per_user_for_create_and_update(memory_store):
    first_user = uuid4()
    second_user = uuid4()
    memories = MemoryService(
        memory_store, max_records_per_user=1, max_content_chars=12, max_metadata_bytes=32
    )
    record = memories.create(first_user, "semantic", "short", {"x": 1})
    with pytest.raises(MemoryQuotaExceeded):
        memories.create(first_user, "episodic", "another")
    other_user_record = memories.create(second_user, "semantic", "isolated")
    assert other_user_record.content == "isolated"
    with pytest.raises(MemoryPayloadLimitExceeded):
        memories.update(first_user, record.id, "semantic", content="this content is too long")
    with pytest.raises(MemoryPayloadLimitExceeded):
        memories.create(uuid4(), "preference", "ok", {"value": "metadata is over the limit"})
