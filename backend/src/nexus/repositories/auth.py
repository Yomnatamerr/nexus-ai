from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from nexus.models import AuthSession, User


class AuthRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_user_by_email(self, email: str) -> User | None:
        return self.session.scalar(select(User).where(User.email == email))

    def get_user(self, user_id: UUID) -> User | None:
        return self.session.get(User, user_id)

    def add_user(self, *, email: str, password_hash: str, display_name: str | None) -> User:
        user = User(email=email, password_hash=password_hash, display_name=display_name)
        self.session.add(user)
        self.session.flush()
        return user

    def add_session(
        self, *, session_id: UUID, user_id: UUID, refresh_jti_hash: str, expires_at: datetime
    ) -> AuthSession:
        auth_session = AuthSession(
            id=session_id,
            user_id=user_id,
            refresh_jti_hash=refresh_jti_hash,
            expires_at=expires_at,
        )
        self.session.add(auth_session)
        self.session.flush()
        return auth_session

    def lock_session(self, session_id: UUID, user_id: UUID) -> AuthSession | None:
        statement = (
            select(AuthSession)
            .where(AuthSession.id == session_id, AuthSession.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.session.scalar(statement)

    def active_session(self, session_id: UUID, user_id: UUID) -> AuthSession | None:
        return self.session.scalar(
            select(AuthSession).where(
                AuthSession.id == session_id,
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
            )
        )

    def revoke_all(self, user_id: UUID, at: datetime) -> None:
        self.session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=at)
        )
