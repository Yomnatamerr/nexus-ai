from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from nexus.platform.database import get_session
from nexus.schemas.workspace import WorkspaceCreate, WorkspaceRead
from nexus.services.workspace import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
SessionDep = Annotated[Session, Depends(get_session)]


def get_workspace_service(session: SessionDep) -> WorkspaceService:
    return WorkspaceService(session)


ServiceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]


@router.post("", status_code=201, response_model=WorkspaceRead)
def create_workspace(data: WorkspaceCreate, service: ServiceDep) -> WorkspaceRead:
    return WorkspaceRead.model_validate(service.create(data.name))


@router.get("", response_model=list[WorkspaceRead])
def list_workspaces(
    service: ServiceDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[WorkspaceRead]:
    return [WorkspaceRead.model_validate(item) for item in service.list(offset=offset, limit=limit)]


@router.get("/{workspace_id}", response_model=WorkspaceRead)
def get_workspace(workspace_id: UUID, service: ServiceDep) -> WorkspaceRead:
    return WorkspaceRead.model_validate(service.get(workspace_id))
