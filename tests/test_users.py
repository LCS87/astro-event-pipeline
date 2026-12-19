def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_create_and_get_user(client):
    resp = client.post(
        "/api/v1/users/",
        json={"name": "Ada Lovelace", "email": "ada@example.com", "password": "segredo123"},
    )
    assert resp.status_code == 201
    user = resp.json()
    assert user["email"] == "ada@example.com"
    assert "hashed_password" not in user and "password" not in user

    resp = client.get(f"/api/v1/users/{user['id']}")
    assert resp.status_code == 200
    assert resp.json()["name"] == "Ada Lovelace"


def test_create_user_duplicate_email_returns_409(client):
    payload = {"name": "Grace", "email": "grace@example.com", "password": "segredo123"}
    assert client.post("/api/v1/users/", json=payload).status_code == 201
    assert client.post("/api/v1/users/", json=payload).status_code == 409


def test_user_not_found(client):
    resp = client.get("/api/v1/users/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404


def test_subscription_flow(client, auth):
    user, headers = auth

    resp = client.post(
        "/api/v1/subscriptions/",
        json={"user_id": user["id"], "topic": "NEO"},
        headers=headers,
    )
    assert resp.status_code == 201
    assert resp.json()["topic"] == "NEO"

    resp = client.get(f"/api/v1/subscriptions/?user_id={user['id']}")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_subscription_without_auth_returns_401(client):
    resp = client.post(
        "/api/v1/subscriptions/",
        json={"user_id": "00000000-0000-0000-0000-000000000000", "topic": "APOD"},
    )
    assert resp.status_code == 401


def test_subscription_for_other_user_returns_403(client, auth):
    _user, headers = auth
    resp = client.post(
        "/api/v1/subscriptions/",
        json={"user_id": "00000000-0000-0000-0000-000000000000", "topic": "APOD"},
        headers=headers,
    )
    assert resp.status_code == 403
