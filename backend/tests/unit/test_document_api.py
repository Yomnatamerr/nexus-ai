import json

from qdrant_client import QdrantClient
from test_auth import auth_headers, login, register

from nexus.services.document_index import (
    DocumentRetriever,
    HashEmbeddingProvider,
    QdrantVectorIndex,
)


def test_document_upload_search_and_delete_are_authenticated_and_user_scoped(workspace_client):
    owner = workspace_client
    qdrant = QdrantClient(":memory:")
    embeddings = HashEmbeddingProvider(32)
    index = QdrantVectorIndex(
        qdrant, "api_test_documents", embeddings.dimensions, create_payload_indexes=False
    )
    owner.app.state.document_vector_index = index
    owner.app.state.document_embeddings = embeddings
    owner.app.state.document_retriever = DocumentRetriever(embeddings, index)
    try:
        created = owner.post(
            "/api/v1/documents",
            files={"file": ("handbook.txt", b"Orion launches on Friday.", "text/plain")},
            data={"metadata": json.dumps({"department": "engineering"})},
        )
        assert created.status_code == 201
        document = created.json()
        assert document["status"] == "ready"
        assert document["metadata"] == {"department": "engineering"}

        found = owner.post(
            "/api/v1/documents/search",
            json={
                "query": "When does Orion launch?",
                "metadata_filters": {"department": "engineering"},
            },
        )
        assert found.status_code == 200
        assert found.json()["results"][0]["source_id"] == "S1"
        assert found.json()["results"][0]["filename"] == "handbook.txt"

        assert register(owner, email="docs-other@example.com").status_code == 201
        other_headers = auth_headers(login(owner, "docs-other@example.com").json())
        path = f"/api/v1/documents/{document['id']}"
        assert owner.get(path, headers=other_headers).status_code == 404
        assert owner.delete(path, headers=other_headers).status_code == 404
        assert owner.get("/api/v1/documents", headers=other_headers).json() == []
        assert (
            owner.post(
                "/api/v1/documents/search",
                json={"query": "Orion launch"},
                headers=other_headers,
            ).json()["results"]
            == []
        )

        reindexed = owner.post(f"{path}/reindex")
        assert reindexed.status_code == 200
        assert reindexed.json()["chunk_count"] == document["chunk_count"]
        assert owner.delete(path).status_code == 204
        assert owner.get(path).status_code == 404
    finally:
        qdrant.close()
