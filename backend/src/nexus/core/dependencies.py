from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from nexus.core.tokens import decode_token
from nexus.models import AuthSession, User
from nexus.platform.config import Settings
from nexus.platform.database import get_session
from nexus.platform.errors import AuthenticationError
from nexus.services.auth import AuthService

_bearer = HTTPBearer(auto_error=False)
SessionDep = Annotated[Session, Depends(get_session)]
CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def get_request_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_request_settings)]


@dataclass(frozen=True)
class AuthenticatedUser:
    user: User
    session: AuthSession


def get_current_user(
    credentials: CredentialsDep, session: SessionDep, settings: SettingsDep
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError
    claims = decode_token(credentials.credentials, settings, "access")
    user_id = UUID(str(claims["sub"]))
    session_id = UUID(str(claims["sid"]))
    service = AuthService(session, settings)
    user = service.repository.get_user(user_id)
    if user is None or not user.is_active:
        raise AuthenticationError
    auth_session = service.require_active_session(user_id, session_id)
    return AuthenticatedUser(user=user, session=auth_session)


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]
