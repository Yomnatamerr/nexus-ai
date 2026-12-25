from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nexus.models import Membership, User, Workspace
from nexus.platform.errors import AuthorizationError, ConflictError, NotFoundError

_ROLE_LEVEL = {"member": 1, "admin": 2, "owner": 3}


class WorkspaceRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, *, user_id: UUID, name: str) -> Workspace:
        workspace = Workspace(name=name)
        self.session.add(workspace)
        self.session.flush()
        self.session.add(Membership(workspace_id=workspace.id, user_id=user_id, role="owner"))
        self.session.flush()
        return workspace

    def require_role(self, workspace_id: UUID, user_id: UUID) -> str:
        role = self.session.scalar(
            select(Membership.role).where(
                Membership.workspace_id == workspace_id, Membership.user_id == user_id
            )
        )
        if role is None:
            raise NotFoundError
        return role

    def get(self, workspace_id: UUID, user_id: UUID) -> Workspace:
        statement = (
            select(Workspace)
            .join(Membership, Membership.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, Membership.user_id == user_id)
        )
        workspace = self.session.scalar(statement)
        if workspace is None:
            raise NotFoundError
        return workspace

    def list_for_user(self, *, user_id: UUID, offset: int, limit: int) -> list[Workspace]:
        statement = (
            select(Workspace)
            .join(Membership, Membership.workspace_id == Workspace.id)
            .where(Membership.user_id == user_id)
            .order_by(Workspace.created_at.desc(), Workspace.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.session.scalars(statement))

    def members(self, workspace_id: UUID, actor_id: UUID) -> list[tuple[User, str]]:
        self.require_role(workspace_id, actor_id)
        statement = (
            select(User, Membership.role)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.workspace_id == workspace_id)
            .order_by(Membership.created_at, User.id)
        )
        return [(user, role) for user, role in self.session.execute(statement)]

    def add_member(
        self, workspace_id: UUID, actor_id: UUID, user_id: UUID, role: str
    ) -> tuple[User, str]:
        actor_role = self.require_role(workspace_id, actor_id)
        if _ROLE_LEVEL[actor_role] < _ROLE_LEVEL["admin"]:
            raise AuthorizationError
        if actor_role == "admin" and role != "member":
            raise AuthorizationError
        user = self.session.get(User, user_id)
        if user is None or not user.is_active:
            raise NotFoundError
        membership = Membership(workspace_id=workspace_id, user_id=user_id, role=role)
        self.session.add(membership)
        try:
            self.session.flush()
        except IntegrityError:
            self.session.rollback()
            raise ConflictError from None
        return user, role

    def change_member_role(
        self, workspace_id: UUID, actor_id: UUID, user_id: UUID, role: str
    ) -> tuple[User, str]:
        if self.require_role(workspace_id, actor_id) != "owner":
            raise AuthorizationError
        membership = self.session.get(Membership, (workspace_id, user_id))
        if membership is None or membership.role == "owner":
            raise NotFoundError
        membership.role = role
        self.session.flush()
        user = self.session.get(User, user_id)
        if user is None:
            raise NotFoundError
        return user, role

    def remove_member(self, workspace_id: UUID, actor_id: UUID, user_id: UUID) -> None:
        actor_role = self.require_role(workspace_id, actor_id)
        if _ROLE_LEVEL[actor_role] < _ROLE_LEVEL["admin"]:
            raise AuthorizationError
        membership = self.session.get(Membership, (workspace_id, user_id))
        if membership is None or membership.role == "owner":
            raise NotFoundError
        if actor_role == "admin" and membership.role != "member":
            raise AuthorizationError
        self.session.execute(
            delete(Membership).where(
                Membership.workspace_id == workspace_id, Membership.user_id == user_id
            )
        )
