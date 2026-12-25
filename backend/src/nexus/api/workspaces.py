from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from nexus.core.dependencies import CurrentUser
from nexus.platform.database import get_session
from nexus.schemas.auth import MemberCreate, MemberRead, MemberRoleUpdate
from nexus.schemas.workspace import WorkspaceCreate, WorkspaceRead
from nexus.services.workspace import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
SessionDep = Annotated[Session, Depends(get_session)]


def get_workspace_service(session: SessionDep) -> WorkspaceService:
    return WorkspaceService(session)


ServiceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=WorkspaceRead)
def create_workspace(
    data: WorkspaceCreate, service: ServiceDep, current: CurrentUser
) -> WorkspaceRead:
    return WorkspaceRead.model_validate(service.create(data.name, current.user.id))


@router.get("", response_model=list[WorkspaceRead])
def list_workspaces(
    service: ServiceDep,
    current: CurrentUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[WorkspaceRead]:
    return [
        WorkspaceRead.model_validate(item)
        for item in service.list_workspaces(current.user.id, offset=offset, limit=limit)
    ]


@router.get("/{workspace_id}", response_model=WorkspaceRead)
def get_workspace(workspace_id: UUID, service: ServiceDep, current: CurrentUser) -> WorkspaceRead:
    return WorkspaceRead.model_validate(service.get(workspace_id, current.user.id))


def member_read(user, role: str) -> MemberRead:
    return MemberRead(user_id=user.id, email=user.email, display_name=user.display_name, role=role)


@router.get("/{workspace_id}/members", response_model=list[MemberRead])
def list_members(workspace_id: UUID, service: ServiceDep, current: CurrentUser) -> list[MemberRead]:
    return [
        member_read(user, role) for user, role in service.members(workspace_id, current.user.id)
    ]


@router.post(
    "/{workspace_id}/members",
    status_code=status.HTTP_201_CREATED,
    response_model=MemberRead,
)
def add_member(
    workspace_id: UUID,
    data: MemberCreate,
    service: ServiceDep,
    current: CurrentUser,
) -> MemberRead:
    user, role = service.add_member(workspace_id, current.user.id, data.user_id, data.role)
    return member_read(user, role)


@router.patch("/{workspace_id}/members/{user_id}", response_model=MemberRead)
def change_member_role(
    workspace_id: UUID,
    user_id: UUID,
    data: MemberRoleUpdate,
    service: ServiceDep,
    current: CurrentUser,
) -> MemberRead:
    user, role = service.change_member_role(workspace_id, current.user.id, user_id, data.role)
    return member_read(user, role)


@router.delete("/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    workspace_id: UUID,
    user_id: UUID,
    service: ServiceDep,
    current: CurrentUser,
) -> Response:
    service.remove_member(workspace_id, current.user.id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
