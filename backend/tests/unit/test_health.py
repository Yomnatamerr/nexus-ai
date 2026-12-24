from unittest.mock import patch

from sqlalchemy.exc import OperationalError


def test_application_starts_and_is_live(client):
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"]


def test_ready_when_database_available(client, database):
    with patch.object(database, "is_ready", return_value=True):
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_when_database_unavailable(client, database):
    with patch.object(
        database.engine,
        "connect",
        side_effect=OperationalError("secret SQL", {}, Exception("password=secret")),
    ):
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "unavailable"
    assert "secret" not in response.text
