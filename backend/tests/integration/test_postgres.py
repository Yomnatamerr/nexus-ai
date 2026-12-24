import os

import pytest
from fastapi.testclient import TestClient

from nexus.app import create_app
from nexus.platform.config import Settings


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Requires a PostgreSQL instance")
def test_postgres_readiness():
    settings = Settings(_env_file=None, DATABASE_URL=os.environ["TEST_DATABASE_URL"])
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/ready").status_code == 200
