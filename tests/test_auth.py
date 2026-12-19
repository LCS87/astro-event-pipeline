from conftest import register_and_login


def test_login_success_and_me(client):
    user, headers = register_and_login(client, email="login@example.com")
    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == user["id"]
    assert resp.json()["email"] == "login@example.com"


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
