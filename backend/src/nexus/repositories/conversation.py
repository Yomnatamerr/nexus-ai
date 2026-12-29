from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexus.models import Conversation
from nexus.platform.errors import NotFoundError


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, user_id: UUID) -> Conversation:
        conversation = Conversation(user_id=user_id)
        self.session.add(conversation)
        self.session.flush()
        return conversation

    def get_owned(self, conversation_id: UUID, user_id: UUID) -> Conversation:
        conversation = self.session.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user_id
            )
        )
        if conversation is None:
            raise NotFoundError
        return conversation

    def list_owned(self, user_id: UUID, *, offset: int, limit: int) -> list[Conversation]:
        statement = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.created_at.desc(), Conversation.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement))
