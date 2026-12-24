def test_unknown_route_is_sanitized(client):
    response = client.get("/missing")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Resource not found"}}


def test_unexpected_error_is_sanitized(settings, database):
    from fastapi.testclient import TestClient

    from nexus.app import create_app

    app = create_app(settings, database)

    @app.get("/test-error")
    def fail():
        raise RuntimeError("password=secret")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/test-error")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text
