import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nexus.core.security import hash_password, verify_password
from nexus.core.tokens import create_token, decode_token, hash_jti
from nexus.models import AuthSession, User
from nexus.platform.config import Settings
from nexus.platform.errors import AuthenticationError, ConflictError
from nexus.repositories.auth import AuthRepository


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repository = AuthRepository(session)

    def register(self, email: str, password: str, display_name: str | None) -> User:
        try:
            user = self.repository.add_user(
                email=email.strip().lower(),
                password_hash=hash_password(password),
                display_name=display_name.strip() if display_name else None,
            )
            self.session.commit()
            self.session.refresh(user)
            return user
        except IntegrityError as exc:
            self.session.rollback()
            raise ConflictError from exc
        except Exception:
            self.session.rollback()
            raise

    def authenticate(self, email: str, password: str) -> tuple[User, AuthSession, str, str]:
        user = self.repository.get_user_by_email(email.strip().lower())
        valid = verify_password(password, user.password_hash if user and user.is_active else None)
        if user is None or not user.is_active or not valid:
            raise AuthenticationError
        return self._new_session(user)

    def _new_session(self, user: User) -> tuple[User, AuthSession, str, str]:
        session_id = uuid4()
        refresh_jti = secrets.token_urlsafe(32)
        refresh, _, refresh_expiry = create_token(
            settings=self.settings,
            user_id=user.id,
            session_id=session_id,
            token_type="refresh",
            lifetime=timedelta(seconds=self.settings.refresh_token_ttl_seconds),
            jti=refresh_jti,
        )
        auth_session = self.repository.add_session(
            session_id=session_id,
            user_id=user.id,
            refresh_jti_hash=hash_jti(refresh_jti),
            expires_at=refresh_expiry,
        )
        access, _, _ = create_token(
            settings=self.settings,
            user_id=user.id,
            session_id=session_id,
            token_type="access",
            lifetime=timedelta(seconds=self.settings.access_token_ttl_seconds),
        )
        self.session.commit()
        return user, auth_session, access, refresh

    def refresh(self, refresh_token: str) -> tuple[User, AuthSession, str, str]:
        claims = decode_token(refresh_token, self.settings, "refresh")
        user_id = UUID(str(claims["sub"]))
        session_id = UUID(str(claims["sid"]))
        jti = str(claims["jti"])
        auth_session = self.repository.lock_session(session_id, user_id)
        user = self.repository.get_user(user_id)
        now = datetime.now(UTC)
        if auth_session is None or user is None or not user.is_active:
            raise AuthenticationError
        expires_at = auth_session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if auth_session.revoked_at is not None or expires_at <= now:
            raise AuthenticationError
        if not hmac.compare_digest(auth_session.refresh_jti_hash, hash_jti(jti)):
            auth_session.revoked_at = now
            self.session.commit()
            raise AuthenticationError
        next_jti = secrets.token_urlsafe(32)
        refresh, _, next_expiry = create_token(
            settings=self.settings,
            user_id=user.id,
            session_id=auth_session.id,
            token_type="refresh",
            lifetime=timedelta(seconds=self.settings.refresh_token_ttl_seconds),
            jti=next_jti,
        )
        access, _, _ = create_token(
            settings=self.settings,
            user_id=user.id,
            session_id=auth_session.id,
            token_type="access",
            lifetime=timedelta(seconds=self.settings.access_token_ttl_seconds),
        )
        auth_session.refresh_jti_hash = hash_jti(next_jti)
        auth_session.expires_at = next_expiry
        self.session.commit()
        return user, auth_session, access, refresh

    def require_active_session(self, user_id: UUID, session_id: UUID) -> AuthSession:
        auth_session = self.repository.active_session(session_id, user_id)
        if auth_session is None:
            raise AuthenticationError
        expires_at = auth_session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at <= datetime.now(UTC):
            raise AuthenticationError
        return auth_session

    def logout(self, auth_session: AuthSession) -> None:
        auth_session.revoked_at = datetime.now(UTC)
        self.session.commit()

    def update_profile(self, user: User, display_name: str | None) -> User:
        user.display_name = display_name.strip() or None if display_name else None
        self.session.commit()
        self.session.refresh(user)
        return user

    def change_password(self, user: User, current_password: str, new_password: str) -> None:
        if not verify_password(current_password, user.password_hash):
            raise AuthenticationError
        user.password_hash = hash_password(new_password)
        self.repository.revoke_all(user.id, datetime.now(UTC))
        self.session.commit()
