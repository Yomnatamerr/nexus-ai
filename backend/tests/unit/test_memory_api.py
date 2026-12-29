from uuid import UUID

from test_auth import auth_headers, login, register


def test_memory_lifecycle_and_cross_user_isolation(workspace_client):
    owner = workspace_client
    created = owner.post(
        "/api/v1/memories",
        json={
            "kind": "preference",
            "content": "Prefers concise code answers",
            "metadata": {"source": "explicit"},
        },
    )
    assert created.status_code == 201
    memory = created.json()
    memory_path = f"/api/v1/memories/preference/{memory['id']}"
    assert owner.get(memory_path).json()["content"] == "Prefers concise code answers"
    assert owner.patch(memory_path, json={"content": "Prefers brief code"}).json()["content"] == (
        "Prefers brief code"
    )

    assert register(owner, email="memory-other@example.com").status_code == 201
    other_tokens = login(owner, "memory-other@example.com").json()
    other_headers = auth_headers(other_tokens)
    assert owner.get(memory_path, headers=other_headers).status_code == 404
    assert owner.delete(memory_path, headers=other_headers).status_code == 404
    assert owner.get("/api/v1/memories?kind=preference", headers=other_headers).json() == []

    assert owner.delete(memory_path).status_code == 204
    assert owner.get(memory_path).status_code == 404


def test_conversation_identity_hides_thread_and_continues_by_owner(workspace_client):
    owner = workspace_client
    first = owner.post("/api/v1/conversations")
    assert first.status_code == 201
    first_conversation = first.json()
    assert "thread_id" not in first_conversation
    conversation_id = first_conversation["id"]

    first_reply = owner.post(
        f"/api/v1/conversations/{conversation_id}/messages", json={"message": "Hello"}
    )
    second_reply = owner.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"message": "Continue our conversation"},
    )
    assert first_reply.status_code == second_reply.status_code == 200
    assert first_reply.json()["execution_id"] != second_reply.json()["execution_id"]
    assert owner.get("/api/v1/conversations").json() == [first_conversation]

    assert register(owner, email="conversation-other@example.com").status_code == 201
    other_headers = auth_headers(login(owner, "conversation-other@example.com").json())
    assert (
        owner.get(
            f"/api/v1/conversations/{conversation_id}/messages", headers=other_headers
        ).status_code
        == 405
    )
    assert (
        owner.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"message": "try another user conversation"},
            headers=other_headers,
        ).status_code
        == 404
    )
    assert owner.get("/api/v1/conversations", headers=other_headers).json() == []


def test_memories_are_shared_across_distinct_user_conversations(workspace_client):
    owner = workspace_client
    user_id = UUID(owner.get("/api/v1/users/me").json()["id"])
    created = owner.post(
        "/api/v1/memories", json={"kind": "semantic", "content": "Works on the Orion project"}
    )
    assert created.status_code == 201
    first = owner.post("/api/v1/conversations").json()
    second = owner.post("/api/v1/conversations").json()
    assert first["id"] != second["id"]

    for conversation in (first, second):
        response = owner.post(
            f"/api/v1/conversations/{conversation['id']}/messages",
            json={"message": "Tell me about the Orion project"},
        )
        assert response.status_code == 200

    stored = owner.get(f"/api/v1/memories/semantic/{created.json()['id']}").json()
    assert stored["id"] == created.json()["id"]
    assert str(user_id) not in str(stored)
