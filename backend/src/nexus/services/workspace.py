from uuid import UUID

from sqlalchemy.orm import Session

from nexus.models import User, Workspace
from nexus.platform.errors import AuthorizationError
from nexus.repositories.workspace import WorkspaceRepository

_ROLE_LEVEL = {"member": 1, "admin": 2, "owner": 3}


class WorkspaceService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = WorkspaceRepository(session)

    def create(self, name: str, user_id: UUID) -> Workspace:
        try:
            workspace = self.repository.add(user_id=user_id, name=name)
            self.session.commit()
            return workspace
        except Exception:
            self.session.rollback()
            raise

    def get(self, workspace_id: UUID, user_id: UUID) -> Workspace:
        self.repository.require_role(workspace_id, user_id)
        return self.repository.get(workspace_id, user_id)

    def list_workspaces(self, user_id: UUID, *, offset: int, limit: int) -> list[Workspace]:
        return self.repository.list_for_user(user_id=user_id, offset=offset, limit=limit)

    def members(self, workspace_id: UUID, actor_id: UUID) -> list[tuple[User, str]]:
        self.repository.require_role(workspace_id, actor_id)
        return self.repository.members(workspace_id, actor_id)

    def add_member(
        self, workspace_id: UUID, actor_id: UUID, user_id: UUID, role: str
    ) -> tuple[User, str]:
        actor_role = self.repository.require_role(workspace_id, actor_id)
        if _ROLE_LEVEL[actor_role] < _ROLE_LEVEL["admin"]:
            raise AuthorizationError
        if actor_role == "admin" and role != "member":
            raise AuthorizationError
        try:
            member = self.repository.add_member(workspace_id, actor_id, user_id, role)
            self.session.commit()
            return member
        except Exception:
            self.session.rollback()
            raise

    def change_member_role(
        self, workspace_id: UUID, actor_id: UUID, user_id: UUID, role: str
    ) -> tuple[User, str]:
        if self.repository.require_role(workspace_id, actor_id) != "owner":
            raise AuthorizationError
        try:
            member = self.repository.change_member_role(workspace_id, actor_id, user_id, role)
            self.session.commit()
            return member
        except Exception:
            self.session.rollback()
            raise

    def remove_member(self, workspace_id: UUID, actor_id: UUID, user_id: UUID) -> None:
        if _ROLE_LEVEL[self.repository.require_role(workspace_id, actor_id)] < _ROLE_LEVEL["admin"]:
            raise AuthorizationError
        try:
            self.repository.remove_member(workspace_id, actor_id, user_id)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
