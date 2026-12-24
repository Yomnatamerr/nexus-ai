from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from nexus.app import create_app
from nexus.models import Base
from nexus.platform.config import Settings
from nexus.platform.database import get_session


@pytest.fixture
def workspace_client(settings, database):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def session_override():
        with factory() as session:
            yield session

    app = create_app(settings, database)
    app.dependency_overrides[get_session] = session_override
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        engine.dispose()


def test_workspace_lifecycle(workspace_client):
    client = workspace_client
    response = client.post("/api/v1/workspaces", json={"name": "  Research  "})
    assert response.status_code == 201
    workspace = response.json()
    assert workspace["name"] == "Research"
    assert client.get(f"/api/v1/workspaces/{workspace['id']}").json() == workspace
    assert client.get("/api/v1/workspaces").json() == [workspace]


def test_workspace_validation_and_not_found(workspace_client):
    assert workspace_client.post("/api/v1/workspaces", json={"name": " "}).status_code == 422
    response = workspace_client.get(f"/api/v1/workspaces/{uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert workspace_client.get("/api/v1/workspaces?limit=101").status_code == 422


def test_openapi_and_version(workspace_client):
    assert workspace_client.get("/api/v1").json()["version"] == "v1"
    assert workspace_client.get("/docs").status_code == 200
    assert "/api/v1/workspaces" in workspace_client.get("/openapi.json").json()["paths"]


def test_production_hides_unauthenticated_routes():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="production",
        DATABASE_URL="postgresql+psycopg://test:password@localhost:5432/test",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/workspaces").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/api/v1").status_code == 200
