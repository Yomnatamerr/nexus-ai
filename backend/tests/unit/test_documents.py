import io
import zipfile
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from nexus.models import Base
from nexus.platform.config import Settings
from nexus.platform.errors import InvalidDocumentError, NotFoundError
from nexus.services.document_index import HashEmbeddingProvider, QdrantVectorIndex
from nexus.services.document_ingestion import (
    DocumentIngestionService,
    chunk_segments,
    extract_document,
)


@pytest.fixture
def document_stack():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    session = Session(engine, expire_on_commit=False)
    qdrant = QdrantClient(":memory:")
    embeddings = HashEmbeddingProvider(32)
    index = QdrantVectorIndex(
        qdrant, "test_documents", embeddings.dimensions, create_payload_indexes=False
    )
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
        DOCUMENT_EMBEDDING_PROVIDER="mock",
        DOCUMENT_EMBEDDING_DIMENSIONS=32,
        DOCUMENT_CHUNK_SIZE_CHARS=200,
        DOCUMENT_CHUNK_OVERLAP_CHARS=30,
    )
    service = DocumentIngestionService(session, index, embeddings, settings)
    try:
        yield service, session, embeddings, index
    finally:
        session.close()
        qdrant.close()
        engine.dispose()


def test_txt_ingestion_semantic_retrieval_metadata_filter_and_reindex(document_stack):
    service, _, _, index = document_stack
    user_id = uuid4()
    other_user = uuid4()
    policy = service.upload(
        user_id,
        "policy.txt",
        b"Orion launch requires security review. The release window is Friday.",
        {"category": "policy", "team": "platform"},
    )
    other = service.upload(
        other_user,
        "private.txt",
        b"Orion launch is delayed until Monday.",
        {"category": "policy"},
    )
    assert policy.status == "ready"
    assert policy.chunk_count == 1

    results = service.search(
        user_id, "When is the Orion launch?", metadata_filters={"category": "policy"}
    )

    assert results
    assert all(row.document_id == policy.id for row in results)
    assert "Friday" in results[0].text
    assert other.id not in {row.document_id for row in results}
    assert service.reindex(user_id, policy.id).status == "ready"
    assert service.search(user_id, "security review")[0].document_id == policy.id

    service.delete(user_id, policy.id)
    assert service.search(user_id, "security review") == []
    # Another user's document remains indexed and is not affected by this delete.
    assert service.search(other_user, "Orion launch")[0].document_id == other.id


def test_docx_text_extraction_and_chunk_overlap():
    xml = b"""<?xml version='1.0' encoding='UTF-8' standalone='yes'?>
    <w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>
      <w:body><w:p><w:r><w:t>DOCX project notes</w:t></w:r></w:p>
      <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Launch Friday</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
      </w:body></w:document>"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)

    extracted = extract_document("docx", buffer.getvalue())
    chunks = chunk_segments(extracted, chunk_size=12, overlap=3)

    assert "DOCX project notes" in extracted[0].text
    assert "Launch Friday" in extracted[0].text
    assert len(chunks) > 1
    assert chunks[0].page is None


def test_pdf_extracts_page_text_and_records_page_attribution(document_stack):
    service, _, _, _ = document_stack
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 14 Tf 72 720 Td (Orion approval on Friday) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    resources = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    page[NameObject("/Resources")] = writer._add_object(resources)
    output = io.BytesIO()
    writer.write(output)

    document = service.upload(uuid4(), "launch.pdf", output.getvalue())

    assert document.status == "ready", document.error_message
    user_id = document.user_id
    results = service.search(user_id, "Orion approval")
    assert results[0].page == 1
    assert "Orion approval" in results[0].text


def test_processing_failure_is_persisted_and_reindex_is_owner_scoped(document_stack):
    service, _, _, _ = document_stack
    owner, other = uuid4(), uuid4()
    failed = service.upload(owner, "broken.pdf", b"not a PDF")
    assert failed.status == "failed"
    assert failed.error_message and failed.error_message.startswith("extracting:")

    with pytest.raises(NotFoundError):
        service.reindex(other, failed.id)
    with pytest.raises(NotFoundError):
        service.delete(other, failed.id)
    with pytest.raises(InvalidDocumentError):
        service.upload(owner, "unsupported.csv", b"data")


def test_txt_requires_utf8_and_oversized_chunk_limits_are_deterministic():
    with pytest.raises(InvalidDocumentError):
        extract_document("txt", b"\xff")
    chunks = chunk_segments(
        [type("Segment", (), {"text": "one two three four five six", "page": 2})()],
        chunk_size=12,
        overlap=3,
    )
    assert all(chunk.page == 2 for chunk in chunks)
    assert all(len(chunk.text) <= 12 for chunk in chunks)
