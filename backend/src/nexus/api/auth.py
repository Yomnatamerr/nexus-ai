from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from nexus.core.dependencies import CurrentUser, SessionDep, SettingsDep
from nexus.models import User
from nexus.schemas.auth import LoginRequest, RefreshRequest, TokenPair, UserRead, UserRegister
from nexus.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["authentication"])


def get_auth_service(session: SessionDep, settings: SettingsDep) -> AuthService:
    return AuthService(session, settings)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def token_pair(access: str, refresh: str, ttl: int) -> TokenPair:
    return TokenPair(
        access_token=access,
        refresh_token=refresh,
        expires_in=ttl,
    )


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(data: UserRegister, service: AuthServiceDep) -> User:
    return service.register(str(data.email), data.password.get_secret_value(), data.display_name)


@router.post("/login", response_model=TokenPair)
def login(data: LoginRequest, service: AuthServiceDep, settings: SettingsDep) -> TokenPair:
    _, _, access, refresh = service.authenticate(str(data.email), data.password.get_secret_value())
    return token_pair(access, refresh, settings.access_token_ttl_seconds)


@router.post("/refresh", response_model=TokenPair)
def refresh(data: RefreshRequest, service: AuthServiceDep, settings: SettingsDep) -> TokenPair:
    _, _, access, refresh_token = service.refresh(data.refresh_token)
    return token_pair(access, refresh_token, settings.access_token_ttl_seconds)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(current: CurrentUser, service: AuthServiceDep) -> Response:
    service.logout(current.session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
