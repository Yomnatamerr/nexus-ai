import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from nexus.app import create_app
from nexus.models import Base
from nexus.platform.config import Settings
from nexus.platform.database import Database, get_session


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://test@localhost:5432/test",
    )


@pytest.fixture
def database(settings: Settings):
    db = Database(settings)
    yield db
    db.close()


@pytest.fixture
def client(settings: Settings, database: Database):
    with TestClient(create_app(settings, database), raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def local_client(settings: Settings, database: Database):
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
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        engine.dispose()


@pytest.fixture
def workspace_client(local_client):
    email = "workspace-owner@example.com"
    registration = local_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Strong-password-123"},
    )
    assert registration.status_code == 201
    tokens = local_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Strong-password-123"},
    ).json()
    local_client.headers.update({"Authorization": f"Bearer {tokens['access_token']}"})
    return local_client
