import pytest
from fastapi.testclient import TestClient

from nexus.app import create_app
from nexus.platform.config import Settings
from nexus.platform.database import Database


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
