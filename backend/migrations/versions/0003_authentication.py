"""Add password authentication, revocable sessions and workspace roles."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import select

revision = "0003_authentication"
down_revision = "0002_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("users", "issuer", existing_type=sa.String(255), nullable=True)
    op.alter_column("users", "subject", existing_type=sa.String(255), nullable=True)
    op.add_column("users", sa.Column("email", sa.String(320), nullable=True))
    op.add_column("users", sa.Column("password_hash", sa.String(512), nullable=True))
    op.add_column("users", sa.Column("display_name", sa.String(120), nullable=True))
    op.add_column(
        "users",
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.add_column(
        "memberships",
        sa.Column("role", sa.String(16), server_default="member", nullable=False),
    )
    op.create_check_constraint(
        "ck_memberships_role", "memberships", "role IN ('owner', 'admin', 'member')"
    )
    op.execute(
        sa.text(
            """
            UPDATE memberships AS member
            SET role = 'owner'
            WHERE member.user_id = (
                SELECT candidate.user_id
                FROM memberships AS candidate
                WHERE candidate.workspace_id = member.workspace_id
                ORDER BY candidate.created_at, candidate.user_id
                LIMIT 1
            )
            """
        )
    )
    op.create_index(
        "uq_memberships_one_owner",
        "memberships",
        ["workspace_id"],
        unique=True,
        postgresql_where=sa.text("role = 'owner'"),
        sqlite_where=sa.text("role = 'owner'"),
    )

    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("refresh_jti_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])


def downgrade() -> None:
    bind = op.get_bind()
    users = sa.table(
        "users",
        sa.column("password_hash", sa.String(512)),
    )
    password_users = bind.scalar(
        select(sa.func.count()).select_from(users).where(users.c.password_hash.is_not(None))
    )
    if password_users:
        raise RuntimeError(
            "Cannot downgrade authentication while password accounts exist. "
            "Export or remove those accounts explicitly first."
        )
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("uq_memberships_one_owner", table_name="memberships")
    op.drop_constraint("ck_memberships_role", "memberships", type_="check")
    op.drop_column("memberships", "role")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_column("users", "updated_at")
    op.drop_column("users", "is_active")
    op.drop_column("users", "display_name")
    op.drop_column("users", "password_hash")
    op.drop_column("users", "email")
    op.alter_column("users", "issuer", existing_type=sa.String(255), nullable=False)
    op.alter_column("users", "subject", existing_type=sa.String(255), nullable=False)
