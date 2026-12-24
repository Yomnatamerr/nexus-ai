from uuid import UUID

from sqlalchemy.orm import Session

from nexus.models import Workspace
from nexus.platform.errors import NotFoundError
from nexus.repositories.workspace import WorkspaceRepository


class WorkspaceService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = WorkspaceRepository(session)

    def create(self, name: str) -> Workspace:
        try:
            workspace = self.repository.add(name)
            self.session.commit()
            return workspace
        except Exception:
            self.session.rollback()
            raise

    def get(self, workspace_id: UUID) -> Workspace:
        workspace = self.repository.get(workspace_id)
        if workspace is None:
            raise NotFoundError
        return workspace

    def list(self, *, offset: int, limit: int) -> list[Workspace]:
        return self.repository.list(offset=offset, limit=limit)
