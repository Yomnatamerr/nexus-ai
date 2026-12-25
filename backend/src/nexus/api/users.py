from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from nexus.api.auth import get_auth_service
from nexus.core.dependencies import CurrentUser
from nexus.schemas.auth import PasswordChange, ProfileUpdate, UserRead
from nexus.services.auth import AuthService

router = APIRouter(prefix="/users", tags=["users"])

ServiceDep = Annotated[AuthService, Depends(get_auth_service)]


@router.get("/me", response_model=UserRead)
def get_profile(current: CurrentUser) -> UserRead:
    return UserRead.model_validate(current.user)


@router.patch("/me", response_model=UserRead)
def update_profile(data: ProfileUpdate, current: CurrentUser, service: ServiceDep) -> UserRead:
    user = service.update_profile(current.user, data.display_name)
    return UserRead.model_validate(user)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: PasswordChange, current: CurrentUser, service: ServiceDep) -> Response:
    service.change_password(
        current.user,
        data.current_password.get_secret_value(),
        data.new_password.get_secret_value(),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
