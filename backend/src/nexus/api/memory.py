from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from langgraph.store.base import BaseStore

from nexus.core.dependencies import CurrentUser
from nexus.schemas.memory import MemoryCreate, MemoryRead, MemoryUpdate
from nexus.services.memory import MemoryKind, MemoryService

router = APIRouter(prefix="/memories", tags=["memory"])


def get_memory_service(request: Request) -> MemoryService:
    store: BaseStore | None = request.app.state.memory_store
    if store is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=503)
    settings = request.app.state.settings
    return MemoryService(
        store,
        semantic_search=request.app.state.semantic_memory_enabled,
        max_records_per_user=settings.memory_max_records_per_user,
        max_metadata_bytes=settings.memory_max_metadata_bytes,
        max_content_chars=settings.memory_max_content_chars,
    )


MemoryServiceDep = Annotated[MemoryService, Depends(get_memory_service)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=MemoryRead)
def create_memory(
    data: MemoryCreate, service: MemoryServiceDep, current: CurrentUser
) -> MemoryRead:
    return MemoryRead.model_validate(
        service.create(current.user.id, data.kind, data.content, data.metadata)
    )


@router.get("", response_model=list[MemoryRead])
def search_memories(
    service: MemoryServiceDep,
    current: CurrentUser,
    query: Annotated[str | None, Query(max_length=2_000)] = None,
    kind: MemoryKind | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[MemoryRead]:
    return [
        MemoryRead.model_validate(record)
        for record in service.search(current.user.id, query=query, kind=kind, limit=limit)
    ]


@router.get("/{kind}/{memory_id}", response_model=MemoryRead)
def get_memory(
    kind: str, memory_id: UUID, service: MemoryServiceDep, current: CurrentUser
) -> MemoryRead:
    return MemoryRead.model_validate(service.get(current.user.id, memory_id, _memory_kind(kind)))


@router.patch("/{kind}/{memory_id}", response_model=MemoryRead)
def update_memory(
    kind: str,
    memory_id: UUID,
    data: MemoryUpdate,
    service: MemoryServiceDep,
    current: CurrentUser,
) -> MemoryRead:
    if not data.model_fields_set:
        from fastapi import HTTPException

        raise HTTPException(status_code=422)
    return MemoryRead.model_validate(
        service.update(
            current.user.id,
            memory_id,
            _memory_kind(kind),
            content=data.content,
            metadata=data.metadata,
        )
    )


@router.delete("/{kind}/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    kind: str, memory_id: UUID, service: MemoryServiceDep, current: CurrentUser
) -> Response:
    service.delete(current.user.id, memory_id, _memory_kind(kind))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _memory_kind(value: str) -> MemoryKind:
    if value not in {"preference", "semantic", "episodic"}:
        from fastapi import HTTPException

        raise HTTPException(status_code=404)
    return value  # type: ignore[return-value]
