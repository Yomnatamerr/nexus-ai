import os
from pathlib import Path
from uuid import UUID

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete

from nexus.app import create_app
from nexus.models import Base, Workspace
from nexus.platform.config import Settings

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires a migrated PostgreSQL test database"
)


def test_migrations_match_models():
    root = Path(__file__).resolve().parents[3]
    scripts = ScriptDirectory.from_config(Config(str(root / "alembic.ini")))
    engine = create_engine(os.environ["TEST_DATABASE_URL"], hide_parameters=True)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            assert context.get_current_revision() == scripts.get_current_head()
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()


def test_workspace_persists_in_postgres():
    url = os.environ["TEST_DATABASE_URL"]
    settings = Settings(_env_file=None, NEXUS_ENV="test", DATABASE_URL=url)
    engine = create_engine(url, hide_parameters=True)
    workspace_id = None
    try:
        with TestClient(create_app(settings)) as client:
            response = client.post("/api/v1/workspaces", json={"name": "Integration test"})
            assert response.status_code == 201
            workspace_id = UUID(response.json()["id"])
            assert client.get(f"/api/v1/workspaces/{workspace_id}").json() == response.json()
    finally:
        if workspace_id is not None:
            with engine.begin() as connection:
                connection.execute(delete(Workspace).where(Workspace.id == workspace_id))
        engine.dispose()
