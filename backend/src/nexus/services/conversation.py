from uuid import UUID

from sqlalchemy.orm import Session

from nexus.models import Conversation
from nexus.repositories.conversation import ConversationRepository


class ConversationService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = ConversationRepository(session)

    def create(self, user_id: UUID) -> Conversation:
        try:
            conversation = self.repository.create(user_id)
            self.session.commit()
            return conversation
        except Exception:
            self.session.rollback()
            raise

    def get_owned(self, conversation_id: UUID, user_id: UUID) -> Conversation:
        return self.repository.get_owned(conversation_id, user_id)

    def list_owned(self, user_id: UUID, *, offset: int, limit: int) -> list[Conversation]:
        return self.repository.list_owned(user_id, offset=offset, limit=limit)
