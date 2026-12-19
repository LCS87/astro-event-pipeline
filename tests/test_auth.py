from conftest import register_and_login


def test_login_success_and_me(client):
    user, headers = register_and_login(client, email="login@example.com")
    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == user["id"]
    assert resp.json()["email"] == "login@example.com"


def test_login_returns_refresh_token_and_refresh_rotates(client):
    client.post(
        "/api/v1/users/",
        json={"name": "R", "email": "r@example.com", "password": "segredo123"},
    )
    login = client.post(
        "/api/v1/auth/login", data={"username": "r@example.com", "password": "segredo123"}
    ).json()
    assert login["refresh_token"]

    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert resp.status_code == 200
    pair = resp.json()
    assert pair["access_token"] != login["access_token"]  # token novo emitido
    me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {pair['access_token']}"})
    assert me.status_code == 200


def test_token_types_are_not_interchangeable(client):
    client.post(
        "/api/v1/users/",
        json={"name": "T", "email": "t@example.com", "password": "segredo123"},
    )
    login = client.post(
        "/api/v1/auth/login", data={"username": "t@example.com", "password": "segredo123"}
    ).json()
    # refresh não serve como access...
    me = client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {login['refresh_token']}"}
    )
    assert me.status_code == 401
    # ...e access não serve como refresh.
    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": login["access_token"]})
    assert resp.status_code == 401


def test_login_wrong_password_returns_401(client):
    client.post(
        "/api/v1/users/",
        json={"name": "A", "email": "a@example.com", "password": "correta123"},
    )
    resp = client.post(
        "/api/v1/auth/login", data={"username": "a@example.com", "password": "errada123"}
    )
    assert resp.status_code == 401


def test_me_without_token_returns_401(client):
    assert client.get("/api/v1/users/me").status_code == 401
    assert (
        client.get("/api/v1/users/me", headers={"Authorization": "Bearer lixo"}).status_code == 401
    )


def test_update_other_user_returns_403(client, auth):
    _me, headers = auth
    other = client.post(
        "/api/v1/users/",
        json={"name": "Vitima", "email": "other@example.com", "password": "segredo123"},
    ).json()
    resp = client.put(f"/api/v1/users/{other['id']}", json={"name": "Invasor"}, headers=headers)
    assert resp.status_code == 403


def test_delete_own_subscription(client, auth):
    user, headers = auth
    sub = client.post(
        "/api/v1/subscriptions/",
        json={"user_id": user["id"], "topic": "APOD"},
        headers=headers,
    ).json()
    resp = client.delete(f"/api/v1/subscriptions/{sub['id']}", headers=headers)
    assert resp.status_code == 204
    assert client.get(f"/api/v1/subscriptions/?user_id={user['id']}").json() == []
