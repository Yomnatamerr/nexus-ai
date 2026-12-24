from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexus.models import Workspace


class WorkspaceRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, name: str) -> Workspace:
        workspace = Workspace(name=name)
        self.session.add(workspace)
        self.session.flush()
        self.session.refresh(workspace)
        return workspace

    def get(self, workspace_id: UUID) -> Workspace | None:
        return self.session.get(Workspace, workspace_id)

    def list(self, *, offset: int, limit: int) -> list[Workspace]:
        statement = (
            select(Workspace)
            .order_by(Workspace.created_at.desc(), Workspace.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement))
