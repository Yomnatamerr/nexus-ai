from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexus.models.document import Document
from nexus.platform.errors import NotFoundError


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, document: Document) -> Document:
        self.session.add(document)
        self.session.commit()
        self.session.refresh(document)
        return document

    def get_owned(self, document_id: UUID, user_id: UUID) -> Document:
        document = self.session.scalar(
            select(Document).where(Document.id == document_id, Document.user_id == user_id)
        )
        if document is None:
            raise NotFoundError
        return document

    def list_owned(self, user_id: UUID) -> list[Document]:
        return list(
            self.session.scalars(
                select(Document)
                .where(Document.user_id == user_id)
                .order_by(Document.created_at.desc())
            )
        )

    def save(self, document: Document) -> Document:
        self.session.add(document)
        self.session.commit()
        self.session.refresh(document)
        return document

    def delete(self, document: Document) -> None:
        self.session.delete(document)
        self.session.commit()
