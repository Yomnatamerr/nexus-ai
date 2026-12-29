import hashlib
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient, models

from nexus.platform.config import Settings
from nexus.platform.errors import DocumentIndexUnavailable


class EmbeddingProvider(Protocol):
    dimensions: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class HashEmbeddingProvider:
    """Deterministic local embedding for tests and offline development only."""

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in re.findall(r"[\w'-]+", text.casefold()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class OpenAIEmbeddingProvider:
    def __init__(self, model: str, dimensions: int, api_key: str) -> None:
        self.dimensions = dimensions
        self._embeddings = OpenAIEmbeddings(model=model, dimensions=dimensions, api_key=api_key)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embeddings.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embeddings.embed_query(text)


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.document_embedding_provider == "mock":
        return HashEmbeddingProvider(settings.document_embedding_dimensions)
    key = settings.document_embedding_api_key
    if key is None:
        raise DocumentIndexUnavailable("Document embedding credentials are not configured")
    return OpenAIEmbeddingProvider(
        settings.document_embedding_model,
        settings.document_embedding_dimensions,
        key.get_secret_value(),
    )


@dataclass(frozen=True)
class RetrievedChunk:
    document_id: UUID
    filename: str
    text: str
    score: float
    page: int | None = None
    metadata: dict[str, Any] | None = None


class QdrantVectorIndex:
    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        dimensions: int,
        *,
        create_payload_indexes: bool = True,
    ) -> None:
        self.client = client
        self.collection = collection
        self.dimensions = dimensions
        self.create_payload_indexes = create_payload_indexes

    def ensure_collection(self) -> None:
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=models.VectorParams(
                    size=self.dimensions, distance=models.Distance.COSINE
                ),
            )
        if not self.create_payload_indexes:
            return
        existing_indexes = self.client.get_collection(self.collection).payload_schema or {}
        for key in ("user_id", "document_id"):
            if key not in existing_indexes:
                self.client.create_payload_index(
                    collection_name=self.collection,
                    field_name=key,
                    field_schema=models.PayloadSchemaType.KEYWORD,
                    wait=True,
                )

    def replace_document(
        self,
        user_id: UUID,
        document_id: UUID,
        chunks: list[tuple[str, list[float], dict[str, Any]]],
    ) -> None:
        self.ensure_collection()
        self.delete_document(user_id, document_id)
        points = [
            models.PointStruct(
                id=payload["chunk_id"],
                vector=vector,
                payload={
                    **payload,
                    "user_id": str(user_id),
                    "document_id": str(document_id),
                    "text": text,
                },
            )
            for text, vector, payload in chunks
        ]
        if points:
            self.client.upsert(collection_name=self.collection, points=points, wait=True)

    def delete_document(self, user_id: UUID, document_id: UUID) -> None:
        if not self.client.collection_exists(self.collection):
            return
        self.client.delete(
            collection_name=self.collection,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="user_id", match=models.MatchValue(value=str(user_id))
                        ),
                        models.FieldCondition(
                            key="document_id", match=models.MatchValue(value=str(document_id))
                        ),
                    ]
                )
            ),
            wait=True,
        )

    def search(
        self,
        user_id: UUID,
        vector: list[float],
        *,
        limit: int = 5,
        document_id: UUID | None = None,
        metadata_filters: dict[str, str | int | float | bool] | None = None,
    ) -> list[RetrievedChunk]:
        if not self.client.collection_exists(self.collection):
            return []
        conditions = [
            models.FieldCondition(key="user_id", match=models.MatchValue(value=str(user_id)))
        ]
        if document_id is not None:
            conditions.append(
                models.FieldCondition(
                    key="document_id", match=models.MatchValue(value=str(document_id))
                )
            )
        for key, value in (metadata_filters or {}).items():
            conditions.append(
                models.FieldCondition(key=f"metadata.{key}", match=models.MatchValue(value=value))
            )
        response = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            query_filter=models.Filter(must=conditions),
            limit=max(1, min(limit, 50)),
            with_payload=True,
        )
        results: list[RetrievedChunk] = []
        for point in response.points:
            payload = point.payload or {}
            results.append(
                RetrievedChunk(
                    document_id=UUID(str(payload["document_id"])),
                    filename=str(payload.get("filename", "document")),
                    text=str(payload.get("text", "")),
                    score=float(point.score or 0.0),
                    page=payload.get("page"),
                    metadata=payload.get("metadata", {}),
                )
            )
        return results


class DocumentRetriever:
    def __init__(self, embeddings: EmbeddingProvider, index: QdrantVectorIndex) -> None:
        self.embeddings = embeddings
        self.index = index

    def search(
        self,
        user_id: UUID,
        query: str,
        *,
        limit: int = 5,
        document_id: UUID | None = None,
        metadata_filters: dict[str, str | int | float | bool] | None = None,
    ) -> list[RetrievedChunk]:
        try:
            vector = self.embeddings.embed_query(query)
            results = self.index.search(
                user_id,
                vector,
                limit=limit,
                document_id=document_id,
                metadata_filters=metadata_filters,
            )
            return [result for result in results if result.score >= 0.15]
        except DocumentIndexUnavailable:
            raise
        except Exception as exc:
            raise DocumentIndexUnavailable from exc


def validate_vectors(vectors: Sequence[Sequence[float]], dimensions: int) -> None:
    if any(len(vector) != dimensions for vector in vectors):
        raise DocumentIndexUnavailable("Embedding dimensions do not match the Qdrant collection")
