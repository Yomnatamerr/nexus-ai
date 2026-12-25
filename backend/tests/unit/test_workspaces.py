from uuid import uuid4

from fastapi.testclient import TestClient
from test_auth import auth_headers, login, register

from nexus.app import create_app
from nexus.platform.config import Settings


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
        NEXUS_JWT_SECRET="production-test-secret-at-least-thirty-two-characters",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/workspaces").status_code == 401
        assert client.get("/api/v1/users/me").status_code == 401
        assert client.get("/docs").status_code == 404
        assert client.get("/api/v1").status_code == 200


def test_workspace_isolation_and_owner_membership_management(workspace_client):
    created = workspace_client.post("/api/v1/workspaces", json={"name": "Private"})
    assert created.status_code == 201
    workspace_id = created.json()["id"]

    second = register(workspace_client, email="other-user@example.com")
    assert second.status_code == 201
    second_user_id = second.json()["id"]
    second_tokens = login(workspace_client, "other-user@example.com").json()
    second_headers = auth_headers(second_tokens)
    assert (
        workspace_client.get(
            f"/api/v1/workspaces/{workspace_id}", headers=second_headers
        ).status_code
        == 404
    )
    assert workspace_client.get("/api/v1/workspaces", headers=second_headers).json() == []
    assert (
        workspace_client.get(
            f"/api/v1/workspaces/{workspace_id}/members", headers=second_headers
        ).status_code
        == 404
    )

    membership = workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"user_id": second_user_id, "role": "member"},
    )
    assert membership.status_code == 201
    assert membership.json()["role"] == "member"
    assert (
        workspace_client.get(
            f"/api/v1/workspaces/{workspace_id}", headers=second_headers
        ).status_code
        == 200
    )
    assert (
        len(
            workspace_client.get(
                f"/api/v1/workspaces/{workspace_id}/members", headers=second_headers
            ).json()
        )
        == 2
    )

    removed = workspace_client.delete(f"/api/v1/workspaces/{workspace_id}/members/{second_user_id}")
    assert removed.status_code == 204
    assert (
        workspace_client.get(
            f"/api/v1/workspaces/{workspace_id}", headers=second_headers
        ).status_code
        == 404
    )


def test_workspace_roles_enforce_owner_and_admin_permissions(workspace_client):
    workspace_id = workspace_client.post("/api/v1/workspaces", json={"name": "Roles"}).json()["id"]
    admin = register(workspace_client, email="admin@example.com").json()
    member = register(workspace_client, email="member@example.com").json()

    assert (
        workspace_client.post(
            f"/api/v1/workspaces/{workspace_id}/members",
            json={"user_id": admin["id"], "role": "admin"},
        ).status_code
        == 201
    )
    admin_tokens = login(workspace_client, "admin@example.com").json()
    admin_headers = auth_headers(admin_tokens)
    member_added = workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"user_id": member["id"], "role": "member"},
        headers=admin_headers,
    )
    assert member_added.status_code == 201
    assert (
        workspace_client.post(
            f"/api/v1/workspaces/{workspace_id}/members",
            json={"user_id": member["id"], "role": "admin"},
            headers=admin_headers,
        ).status_code
        == 403
    )
    assert (
        workspace_client.patch(
            f"/api/v1/workspaces/{workspace_id}/members/{member['id']}",
            json={"role": "admin"},
            headers=admin_headers,
        ).status_code
        == 403
    )
    assert (
        workspace_client.patch(
            f"/api/v1/workspaces/{workspace_id}/members/{admin['id']}",
            json={"role": "member"},
        ).status_code
        == 200
    )
    assert (
        workspace_client.patch(
            f"/api/v1/workspaces/{workspace_id}/members/{workspace_client.get('/api/v1/users/me').json()['id']}",
            json={"role": "member"},
        ).status_code
        == 404
    )
