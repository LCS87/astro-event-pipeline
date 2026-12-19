from conftest import FakeQueueService


def test_list_events_empty(client):
    resp = client.get("/api/v1/events/")
    assert resp.status_code == 200
    assert resp.json() == []


def test_trigger_ingestion_requires_auth(client):
    resp = client.post(
        "/api/v1/events/trigger-ingestion",
        json={"action": "fetch_nasa_data", "source": "NEO"},
    )
    assert resp.status_code == 401


def test_trigger_ingestion_regular_user_returns_403(client, auth):
    _user, headers = auth
    resp = client.post(
        "/api/v1/events/trigger-ingestion",
        json={"action": "fetch_nasa_data", "source": "NEO"},
        headers=headers,
    )
    assert resp.status_code == 403


def test_trigger_ingestion_returns_202_and_enqueues(client, admin_auth):
    _user, headers = admin_auth
    resp = client.post(
        "/api/v1/events/trigger-ingestion",
        json={"action": "fetch_nasa_data", "source": "APOD"},
        headers=headers,
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "accepted"
    assert body["queue"] == "fake-queue"
    assert FakeQueueService.last_payload == {"action": "fetch_nasa_data", "source": "APOD"}


def test_nasa_apod_uses_cache_and_client(client):
    """O proxy da APOD deve responder via NASAClient injetado (sem rede real)."""
    from app.routers.events import get_nasa_client

    class FakeNASA:
        def get_apod(self, date=None):
            return {"title": "Pilares da Criação", "date": date or "today"}

    app = client.app
    app.dependency_overrides[get_nasa_client] = FakeNASA
    try:
        resp = client.get("/api/v1/events/nasa/apod?date=2026-12-19")
        assert resp.status_code == 200
        assert resp.json()["title"] == "Pilares da Criação"
    finally:
        app.dependency_overrides.pop(get_nasa_client, None)
