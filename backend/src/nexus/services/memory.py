import json
import re
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from langgraph.store.base import BaseStore
from pydantic import BaseModel

from nexus.platform.errors import MemoryPayloadLimitExceeded, MemoryQuotaExceeded, NotFoundError

MemoryKind = Literal["preference", "semantic", "episodic"]
_KINDS: tuple[MemoryKind, ...] = ("preference", "semantic", "episodic")
_TOKEN_PATTERN = re.compile(r"[a-z0-9]+", re.IGNORECASE)


class MemoryRecord(BaseModel):
    id: UUID
    kind: MemoryKind
    content: str
    metadata: dict[str, Any]
    created_at: str
    updated_at: str
    relevance: float | None = None


class MemoryService:
    """User-scoped long-term memory over a LangGraph BaseStore."""

    def __init__(
        self,
        store: BaseStore,
        *,
        semantic_search: bool = False,
        max_records_per_user: int = 500,
        max_metadata_bytes: int = 4096,
        max_content_chars: int = 8000,
    ) -> None:
        self.store = store
        self.semantic_search = semantic_search
        self.max_records_per_user = max_records_per_user
        self.max_metadata_bytes = max_metadata_bytes
        self.max_content_chars = max_content_chars

    def create(
        self,
        user_id: UUID,
        kind: MemoryKind,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryRecord:
        self._validate_payload(content, metadata or {})
        count = sum(
            len(
                self.store.search(
                    _namespace(user_id, memory_kind), limit=self.max_records_per_user + 1
                )
            )
            for memory_kind in _KINDS
        )
        if count >= self.max_records_per_user:
            raise MemoryQuotaExceeded
        now = _now()
        record = MemoryRecord(
            id=uuid4(),
            kind=kind,
            content=content,
            metadata=metadata or {},
            created_at=now,
            updated_at=now,
        )
        self.store.put(_namespace(user_id, kind), str(record.id), record.model_dump(mode="json"))
        return record

    def get(self, user_id: UUID, memory_id: UUID, kind: MemoryKind) -> MemoryRecord:
        item = self.store.get(_namespace(user_id, kind), str(memory_id))
        if item is None:
            raise NotFoundError
        return MemoryRecord.model_validate({**item.value, "relevance": None})

    def update(
        self,
        user_id: UUID,
        memory_id: UUID,
        kind: MemoryKind,
        *,
        content: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryRecord:
        record = self.get(user_id, memory_id, kind)
        new_content = content if content is not None else record.content
        new_metadata = metadata if metadata is not None else record.metadata
        self._validate_payload(new_content, new_metadata)
        updated = record.model_copy(
            update={
                "content": new_content,
                "metadata": new_metadata,
                "updated_at": _now(),
            }
        )
        self.store.put(_namespace(user_id, kind), str(memory_id), updated.model_dump(mode="json"))
        return updated

    def _validate_payload(self, content: str, metadata: dict[str, Any]) -> None:
        if not content.strip() or len(content) > self.max_content_chars:
            raise MemoryPayloadLimitExceeded
        try:
            metadata_bytes = len(
                json.dumps(
                    metadata, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                ).encode("utf-8")
            )
        except (TypeError, ValueError):
            raise MemoryPayloadLimitExceeded from None
        if metadata_bytes > self.max_metadata_bytes:
            raise MemoryPayloadLimitExceeded

    def delete(self, user_id: UUID, memory_id: UUID, kind: MemoryKind) -> None:
        self.get(user_id, memory_id, kind)
        self.store.delete(_namespace(user_id, kind), str(memory_id))

    def search(
        self,
        user_id: UUID,
        *,
        query: str | None = None,
        kind: MemoryKind | None = None,
        limit: int = 10,
    ) -> list[MemoryRecord]:
        kinds = (kind,) if kind is not None else _KINDS
        records: list[MemoryRecord] = []
        for memory_kind in kinds:
            namespace = _namespace(user_id, memory_kind)
            if query and self.semantic_search:
                items = self.store.search(namespace, query=query, limit=limit)
                records.extend(
                    MemoryRecord.model_validate({**item.value, "relevance": item.score})
                    for item in items
                    if item.score is None or item.score >= 0.15
                )
                continue
            items = self.store.search(namespace, limit=100 if query else limit)
            kind_records = [
                MemoryRecord.model_validate({**item.value, "relevance": None}) for item in items
            ]
            if query:
                query_tokens = _tokens(query)
                ranked = [
                    (record, _overlap(query_tokens, _tokens(record.content)))
                    for record in kind_records
                ]
                records.extend(
                    record.model_copy(update={"relevance": score})
                    for record, score in sorted(ranked, key=lambda pair: pair[1], reverse=True)
                    if score > 0
                )
            else:
                records.extend(kind_records)
        if query:
            records.sort(key=lambda record: record.relevance or 0, reverse=True)
        else:
            records.sort(key=lambda record: record.updated_at, reverse=True)
        return records[:limit]

    def build_context(
        self, user_id: UUID, query: str, *, max_chars: int = 4000, limit: int = 6
    ) -> str:
        """Return a small, query-filtered context block instead of dumping stored memories."""
        if max_chars <= 0 or not query.strip():
            return ""
        records = self.search(user_id, query=query, limit=limit)
        lines: list[str] = []
        remaining = max_chars
        for record in records:
            line = f"[{record.kind}] {record.content.strip()}"
            if len(line) > remaining:
                if remaining < 40:
                    break
                line = line[: remaining - 1].rstrip() + "…"
            lines.append(line)
            remaining -= len(line) + 1
            if remaining <= 0:
                break
        return "\n".join(lines)


def _namespace(user_id: UUID, kind: MemoryKind) -> tuple[str, ...]:
    return ("nexus", "users", str(user_id), "memory", kind)


def _tokens(value: str) -> set[str]:
    return set(_TOKEN_PATTERN.findall(value.lower()))


def _overlap(query_tokens: set[str], content_tokens: set[str]) -> float:
    return len(query_tokens & content_tokens) / max(1, len(query_tokens))


def _now() -> str:
    return datetime.now(UTC).isoformat()
