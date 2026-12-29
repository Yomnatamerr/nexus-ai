import hashlib
import io
import json
import uuid
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any
from uuid import UUID, uuid5

from pypdf import PdfReader
from sqlalchemy.orm import Session

from nexus.models.document import Document
from nexus.platform.config import Settings
from nexus.platform.errors import InvalidDocumentError
from nexus.repositories.document import DocumentRepository
from nexus.services.document_index import (
    DocumentRetriever,
    EmbeddingProvider,
    QdrantVectorIndex,
    RetrievedChunk,
    validate_vectors,
)

_DOCUMENT_NAMESPACE = uuid.UUID("47af4fe4-6ee5-4da5-a13d-0269789b6b53")
_ALLOWED_TYPES = {".pdf": "pdf", ".docx": "docx", ".txt": "txt"}


@dataclass(frozen=True)
class ExtractedSegment:
    text: str
    page: int | None = None


@dataclass(frozen=True)
class DocumentChunk:
    text: str
    index: int
    page: int | None


class DocumentIngestionService:
    """Persistent document ingestion with explicit, inspectable processing stages."""

    def __init__(
        self,
        session: Session,
        index: QdrantVectorIndex,
        embeddings: EmbeddingProvider,
        settings: Settings,
    ) -> None:
        self.repository = DocumentRepository(session)
        self.index = index
        self.embeddings = embeddings
        self.settings = settings

    def upload(
        self,
        user_id: UUID,
        filename: str,
        content: bytes,
        metadata: dict[str, Any] | None = None,
    ) -> Document:
        safe_name = PurePath(filename.replace("\\", "/")).name[:255]
        suffix = PurePath(safe_name).suffix.casefold()
        file_type = _ALLOWED_TYPES.get(suffix)
        if file_type is None:
            raise InvalidDocumentError("Only PDF, DOCX and TXT files are supported")
        if not content:
            raise InvalidDocumentError("The uploaded file is empty")
        if len(content) > self.settings.document_max_upload_bytes:
            raise InvalidDocumentError("The uploaded file exceeds the configured size limit")
        try:
            metadata_bytes = len(
                json.dumps(metadata or {}, ensure_ascii=False, allow_nan=False).encode("utf-8")
            )
        except (TypeError, ValueError) as exc:
            raise InvalidDocumentError("Document metadata must be valid JSON") from exc
        if metadata_bytes > self.settings.document_metadata_max_bytes:
            raise InvalidDocumentError("Document metadata exceeds the configured size limit")
        document = Document(
            user_id=user_id,
            filename=safe_name,
            file_type=file_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            source_data=content,
            metadata_json=metadata or {},
            status="uploaded",
            chunk_count=0,
        )
        self.repository.create(document)
        self.reindex(user_id, document.id)
        return document

    def reindex(self, user_id: UUID, document_id: UUID) -> Document:
        document = self.repository.get_owned(document_id, user_id)
        stage = "extracting"
        try:
            self.index.delete_document(user_id, document_id)
            self._status(document, stage)
            segments = extract_document(document.file_type, document.source_data)
            stage = "chunking"
            self._status(document, stage)
            chunks = chunk_segments(
                segments,
                self.settings.document_chunk_size_chars,
                self.settings.document_chunk_overlap_chars,
            )
            if not chunks:
                raise InvalidDocumentError("No extractable text was found in the document")
            stage = "embedding"
            self._status(document, stage)
            vectors: list[list[float]] = []
            for start in range(0, len(chunks), 64):
                vectors.extend(
                    self.embeddings.embed_documents(
                        [chunk.text for chunk in chunks[start : start + 64]]
                    )
                )
            validate_vectors(vectors, self.embeddings.dimensions)
            if len(vectors) != len(chunks):
                raise InvalidDocumentError("Embedding provider returned an incomplete result")
            stage = "indexing"
            self._status(document, stage)
            points = []
            for chunk, vector in zip(chunks, vectors, strict=True):
                points.append(
                    (
                        chunk.text,
                        vector,
                        {
                            "chunk_id": str(
                                uuid5(_DOCUMENT_NAMESPACE, f"{document.id}:{chunk.index}")
                            ),
                            "filename": document.filename,
                            "page": chunk.page,
                            "chunk_index": chunk.index,
                            "metadata": document.metadata_json,
                            "sha256": document.sha256,
                        },
                    )
                )
            self.index.replace_document(user_id, document_id, points)
            document.chunk_count = len(chunks)
            return self._status(document, "ready")
        except Exception as exc:
            try:
                self.index.delete_document(user_id, document_id)
            except Exception:
                pass
            document.chunk_count = 0
            return self._status(
                document,
                "failed",
                f"{stage}: {type(exc).__name__}: {str(exc)[:500]}",
            )

    def delete(self, user_id: UUID, document_id: UUID) -> None:
        document = self.repository.get_owned(document_id, user_id)
        self.index.delete_document(user_id, document_id)
        self.repository.delete(document)

    def list_documents(self, user_id: UUID) -> list[Document]:
        return self.repository.list_owned(user_id)

    def get(self, user_id: UUID, document_id: UUID) -> Document:
        return self.repository.get_owned(document_id, user_id)

    def search(
        self,
        user_id: UUID,
        query: str,
        *,
        limit: int = 5,
        document_id: UUID | None = None,
        metadata_filters: dict[str, str | int | float | bool] | None = None,
    ) -> list[RetrievedChunk]:
        if document_id is not None:
            self.repository.get_owned(document_id, user_id)
        return DocumentRetriever(self.embeddings, self.index).search(
            user_id,
            query,
            limit=limit,
            document_id=document_id,
            metadata_filters=metadata_filters,
        )

    def _status(self, document: Document, status: str, error: str | None = None) -> Document:
        document.status = status
        document.error_message = error
        return self.repository.save(document)


def extract_document(file_type: str, data: bytes) -> list[ExtractedSegment]:
    if file_type == "txt":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InvalidDocumentError("TXT documents must use UTF-8 encoding") from exc
        return [ExtractedSegment(text)]
    if file_type == "pdf":
        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            return [
                ExtractedSegment(page.extract_text() or "", page=index + 1)
                for index, page in enumerate(reader.pages)
            ]
        except Exception as exc:
            raise InvalidDocumentError("The PDF could not be read") from exc
    if file_type == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                xml = ET.fromstring(archive.read("word/document.xml"))
            namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            parts = [
                "".join(node.text or "" for node in paragraph.findall(".//w:t", namespace))
                for paragraph in xml.findall(".//w:p", namespace)
            ]
            parts = [part.strip() for part in parts if part.strip()]
            return [ExtractedSegment("\n".join(parts))]
        except Exception as exc:
            raise InvalidDocumentError("The DOCX document could not be read") from exc
    raise InvalidDocumentError("Unsupported document type")


def chunk_segments(
    segments: list[ExtractedSegment], chunk_size: int, overlap: int
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for segment in segments:
        text = segment.text.strip()
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start + chunk_size // 2, end)
                if boundary > start:
                    end = boundary
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append(DocumentChunk(chunk_text, len(chunks), segment.page))
            if end >= len(text):
                break
            next_start = max(start + 1, end - overlap)
            start = next_start
    return chunks
