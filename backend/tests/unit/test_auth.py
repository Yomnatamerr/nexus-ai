from uuid import uuid4


def register(client, email=None, password="Strong-password-123", display_name=None):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email or f"{uuid4().hex}@example.com",
            "password": password,
            "display_name": display_name,
        },
    )


def login(client, email, password="Strong-password-123"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def auth_headers(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_registration_login_and_duplicate_email(local_client):
    email = "  Person@Example.com "
    registered = register(local_client, email=email, display_name=" Person ")
    assert registered.status_code == 201
    profile = registered.json()
    assert profile["email"] == "person@example.com"
    assert profile["display_name"] == "Person"
    assert "password" not in profile
    assert "password_hash" not in profile
    assert register(local_client, email="PERSON@example.com").status_code == 409

    signed_in = login(local_client, "PERSON@example.com")
    assert signed_in.status_code == 200
    tokens = signed_in.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 900
    assert (
        local_client.get("/api/v1/users/me", headers=auth_headers(tokens)).json()["id"]
        == profile["id"]
    )


def test_registration_validation_and_generic_login_error(local_client):
    assert register(local_client, email="invalid", password="short").status_code == 422
    missing = login(local_client, "missing@example.com", "Strong-password-123")
    wrong = register(local_client, email="known@example.com")
    assert wrong.status_code == 201
    wrong = login(local_client, "known@example.com", "incorrect-password")
    assert missing.status_code == wrong.status_code == 401
    assert missing.json() == wrong.json()
    assert local_client.get("/api/v1/users/me").status_code == 401


def test_refresh_rotation_replay_revokes_session(local_client):
    assert register(local_client, email="rotate@example.com").status_code == 201
    tokens = login(local_client, "rotate@example.com").json()
    rotated = local_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert rotated.status_code == 200
    current = rotated.json()
    assert current["refresh_token"] != tokens["refresh_token"]
    assert local_client.get("/api/v1/users/me", headers=auth_headers(current)).status_code == 200

    replay = local_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert replay.status_code == 401
    assert local_client.get("/api/v1/users/me", headers=auth_headers(current)).status_code == 401


def test_logout_revokes_access_and_refresh_tokens(local_client):
    assert register(local_client, email="logout@example.com").status_code == 201
    tokens = login(local_client, "logout@example.com").json()
    assert local_client.post("/api/v1/auth/logout", headers=auth_headers(tokens)).status_code == 204
    assert local_client.get("/api/v1/users/me", headers=auth_headers(tokens)).status_code == 401
    assert (
        local_client.post(
            "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        ).status_code
        == 401
    )


def test_profile_update_and_password_change_revoke_sessions(local_client):
    assert register(local_client, email="profile@example.com").status_code == 201
    first = login(local_client, "profile@example.com").json()
    response = local_client.patch(
        "/api/v1/users/me",
        json={"display_name": "  New Name "},
        headers=auth_headers(first),
    )
    assert response.status_code == 200
    assert response.json()["display_name"] == "New Name"

    changed = local_client.post(
        "/api/v1/users/me/password",
        json={
            "current_password": "Strong-password-123",
            "new_password": "New-strong-password-456",
        },
        headers=auth_headers(first),
    )
    assert changed.status_code == 204
    assert local_client.get("/api/v1/users/me", headers=auth_headers(first)).status_code == 401
    assert login(local_client, "profile@example.com").status_code == 401
    assert login(local_client, "profile@example.com", "New-strong-password-456").status_code == 200


def test_access_tokens_cannot_be_used_as_refresh_tokens(local_client):
    assert register(local_client, email="type@example.com").status_code == 201
    tokens = login(local_client, "type@example.com").json()
    assert (
        local_client.post(
            "/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]}
        ).status_code
        == 401
    )
