import json
import re
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from nexus.core.dependencies import CurrentUser
from nexus.platform.database import get_session
from nexus.platform.errors import DocumentIndexUnavailable, InvalidDocumentError
from nexus.schemas.document import (
    DocumentChunkRead,
    DocumentRead,
    DocumentSearchRequest,
    DocumentSearchResponse,
)
from nexus.services.document_index import RetrievedChunk
from nexus.services.document_ingestion import DocumentIngestionService

router = APIRouter(prefix="/documents", tags=["documents"])
SessionDep = Annotated[Session, Depends(get_session)]
_METADATA_KEY = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def get_document_service(request: Request, session: SessionDep) -> DocumentIngestionService:
    index = request.app.state.document_vector_index
    if index is None:
        raise DocumentIndexUnavailable
    embeddings = request.app.state.document_embeddings
    if embeddings is None:
        from nexus.services.document_index import build_embedding_provider

        embeddings = build_embedding_provider(request.app.state.settings)
    return DocumentIngestionService(session, index, embeddings, request.app.state.settings)


DocumentServiceDep = Annotated[DocumentIngestionService, Depends(get_document_service)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DocumentRead)
async def upload_document(
    service: DocumentServiceDep,
    current: CurrentUser,
    request: Request,
    file: Annotated[UploadFile, File()],
    metadata: Annotated[str | None, Form()] = None,
) -> DocumentRead:
    content = await file.read(request.app.state.settings.document_max_upload_bytes + 1)
    metadata_value: dict = {}
    if metadata:
        try:
            metadata_value = json.loads(metadata)
        except json.JSONDecodeError as exc:
            raise InvalidDocumentError("Metadata must contain valid JSON") from exc
        if not isinstance(metadata_value, dict):
            raise InvalidDocumentError("Metadata must be a JSON object")
    document = service.upload(current.user.id, file.filename or "upload", content, metadata_value)
    return DocumentRead.model_validate(document)


@router.get("", response_model=list[DocumentRead])
def list_documents(service: DocumentServiceDep, current: CurrentUser) -> list[DocumentRead]:
    return [DocumentRead.model_validate(item) for item in service.list_documents(current.user.id)]


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: UUID, service: DocumentServiceDep, current: CurrentUser
) -> DocumentRead:
    return DocumentRead.model_validate(service.get(current.user.id, document_id))


@router.post("/{document_id}/reindex", response_model=DocumentRead)
def reindex_document(
    document_id: UUID, service: DocumentServiceDep, current: CurrentUser
) -> DocumentRead:
    return DocumentRead.model_validate(service.reindex(current.user.id, document_id))


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: UUID, service: DocumentServiceDep, current: CurrentUser
) -> Response:
    service.delete(current.user.id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/search", response_model=DocumentSearchResponse)
def search_documents(
    data: DocumentSearchRequest, service: DocumentServiceDep, current: CurrentUser
) -> DocumentSearchResponse:
    filter_size = len(json.dumps(data.metadata_filters, ensure_ascii=False).encode("utf-8"))
    if (
        len(data.metadata_filters) > 10
        or filter_size > service.settings.document_metadata_max_bytes
        or any(not _METADATA_KEY.fullmatch(key) for key in data.metadata_filters)
    ):
        raise HTTPException(status_code=422, detail="Invalid metadata filter")
    results = service.search(
        current.user.id,
        data.query,
        limit=data.limit,
        document_id=data.document_id,
        metadata_filters=data.metadata_filters,
    )
    return DocumentSearchResponse(results=_search_rows(results))


def _search_rows(results: list[RetrievedChunk]) -> list[DocumentChunkRead]:
    rows: list[DocumentChunkRead] = []
    sources: dict[tuple[UUID, int | None], str] = {}
    for result in results:
        key = (result.document_id, result.page)
        source_id = sources.setdefault(key, f"S{len(sources) + 1}")
        rows.append(
            DocumentChunkRead(
                source_id=source_id,
                document_id=result.document_id,
                filename=result.filename,
                page=result.page,
                relevance=result.score,
                text=result.text,
                metadata=result.metadata or {},
            )
        )
    return rows
