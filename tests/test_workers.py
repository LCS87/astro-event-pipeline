"""Testes das Lambdas com funções puras e senders falsos (sem AWS, sem rede)."""

from ingestion_lambda.handler import extract_apod_event, extract_events
from ingestion_lambda.handler import handler as ingestion_handler
from notification_lambda.handler import format_message
from notification_lambda.handler import handler as notification_handler

NEO_FEED = {
    "near_earth_objects": {
        "2026-12-19": [
            {
                "id": "99942",
                "name": "99942 Apophis",
                "nasa_jpl_url": "https://ssd.jpl.nasa.gov/99942",
                "is_potentially_hazardous_asteroid": True,
                "close_approach_data": [
                    {
                        "close_approach_date": "2026-12-19",
                        "miss_distance": {"kilometers": "12345.6"},
                    }
                ],
            }
        ]
    }
}


def test_extract_events_flattens_neo_feed():
    events = extract_events(NEO_FEED)
    assert len(events) == 1
    assert events[0]["external_id"] == "99942"
    assert events[0]["topic"] == "NEO"
    assert events[0]["miss_distance_km"] == "12345.6"


APOD_PAYLOAD = {
    "date": "2026-12-19",
    "title": "Pilares da Criação",
    "explanation": "Uma foto de berçário estelar...",
    "hdurl": "https://example.invalid/apod.jpg",
    "media_type": "image",
}


def test_extract_apod_event():
    event = extract_apod_event(APOD_PAYLOAD)
    assert event["topic"] == "APOD"
    assert event["external_id"] == "APOD-2026-12-19"  # único por dia (idempotente)
    assert event["url"] == "https://example.invalid/apod.jpg"


def test_ingestion_apod_source_routes_to_apod():
    sent = []
    result = ingestion_handler(
        {"action": "fetch_nasa_data", "source": "APOD"},
        fetch=lambda: (_ for _ in ()).throw(AssertionError("NEO não deve ser buscado")),
        fetch_apod_func=lambda date=None: APOD_PAYLOAD,
        send=sent.append,
        persist=lambda event: "evt-apod",
    )
    assert result["enqueued"] == 1
    assert sent[0]["topic"] == "APOD"
    assert sent[0]["event_id"] == "evt-apod"


def test_ingestion_source_all_fetches_both():
    sent = []
    result = ingestion_handler(
        {"action": "fetch_nasa_data", "source": "ALL"},
        fetch=lambda: NEO_FEED,
        fetch_apod_func=lambda date=None: APOD_PAYLOAD,
        send=sent.append,
        persist=lambda event: None,
    )
    assert result["enqueued"] == 2
    assert {m["topic"] for m in sent} == {"NEO", "APOD"}


def test_format_message_includes_description():
    msg = format_message({"title": "Foto", "description": "texto longo " * 100})
    assert "..." in msg


def test_ingestion_handler_persists_and_sends_to_notification_queue():
    sent = []
    persisted = []

    def fake_persist(event):
        persisted.append(event["external_id"])
        return "evt-123"

    result = ingestion_handler(
        {"action": "fetch_nasa_data"},
        fetch=lambda: NEO_FEED,
        send=sent.append,
        persist=fake_persist,
    )
    assert result["enqueued"] == 1
    assert persisted == ["99942"]
    assert sent[0]["title"] == "99942 Apophis"
    assert sent[0]["event_id"] == "evt-123"  # id persistido viaja na mensagem SQS


def test_ingestion_survives_persistence_failure():
    sent = []

    def broken_persist(event):
        raise RuntimeError("banco fora do ar")

    result = ingestion_handler(
        {"action": "fetch_nasa_data"},
        fetch=lambda: NEO_FEED,
        send=sent.append,
        persist=broken_persist,
    )
    assert result["enqueued"] == 1
    assert sent[0]["event_id"] is None  # degrada, mas o alerta continua no fluxo


def test_ingestion_handler_accepts_inline_payload():
    sent = []
    result = ingestion_handler(
        {"action": "fetch_nasa_data", "payload": NEO_FEED},
        fetch=lambda: {},  # não deve ser chamado com payload inline
        send=sent.append,
        persist=lambda event: None,
    )
    assert result["enqueued"] == 1


def test_ingestion_handler_accepts_sqs_record_format():
    import json

    event = {"Records": [{"body": json.dumps({"action": "fetch_nasa_data"})}]}
    sent = []
    result = ingestion_handler(
        event, fetch=lambda: NEO_FEED, send=sent.append, persist=lambda event: None
    )
    assert result["enqueued"] == 1


def test_notification_formats_message_and_publishes():
    published = []
    event = {
        "Records": [
            {
                "body": '{"topic":"NEO","title":"99942 Apophis","event_date":"2026-12-19",'
                '"miss_distance_km":"12345.6","is_potentially_hazardous":true,'
                '"url":"https://ssd.jpl.nasa.gov/99942","source":"NASA_NEO"}'
            }
        ]
    }
    logs = []
    result = notification_handler(
        event,
        subscribers=[{"user_id": "u1", "email": "a@b.com"}],
        publish=lambda msg, subject="": published.append(msg) or "msg-1",
        log=lambda *args: logs.append(args),
    )
    assert result["results"][0]["notified"] == 1
    assert "99942 Apophis" in published[0]
    assert logs == [("u1", None, "SNS", "sent", published[0])]


def test_notification_sends_email_when_configured(monkeypatch):
    import notification_lambda.handler as handler_module
    from shared import config as worker_config

    monkeypatch.setattr(worker_config, "EMAIL_FROM", "alerts@example.com")
    sent_emails, logs = [], []
    result = handler_module.process_event(
        {"topic": "NEO", "title": "X", "event_id": "evt-9"},
        subscribers=[{"user_id": "u1", "email": "a@b.com"}],
        publish=lambda msg, subject="": "msg-1",
        send_email=lambda to, subject, body: sent_emails.append((to, subject)),
        log=lambda *args: logs.append(args),
    )
    assert result["event_id"] == "evt-9"
    assert sent_emails and sent_emails[0][0] == "a@b.com"
    assert ("u1", "evt-9", "SNS", "sent", result["message"]) in logs
    assert ("u1", "evt-9", "EMAIL", "sent", result["message"]) in logs


def test_notification_publish_failure_logs_failed_and_raises():
    import pytest

    logs = []

    def broken_publish(msg, subject=""):
        raise RuntimeError("SNS fora do ar")

    with pytest.raises(RuntimeError):
        notification_handler(
            {"topic": "NEO", "title": "X", "event_id": "evt-1"},
            subscribers=[{"user_id": "u1", "email": "a@b.com"}],
            publish=broken_publish,
            log=lambda *args: logs.append(args),
        )
    assert logs and logs[0][2:] == ("SNS", "failed", logs[0][4])


def test_notification_ignores_sns_envelope():
    """Mensagem já publicada no SNS nunca deve ser reprocessada como evento."""
    result = notification_handler(
        {"Type": "Notification", "TopicArn": "arn:aws:sns:x", "Message": "[ASTRO ALERT] X"},
        subscribers=[{"user_id": "u1", "email": "a@b.com"}],
        publish=lambda msg, subject="": "nao-deve-publicar",
        log=lambda *args: None,
    )
    assert result["results"][0] == {"notified": 0, "skipped": "sns-envelope"}


def test_format_message_mentions_hazardous_flag():
    msg = format_message({"title": "X", "is_potentially_hazardous": True})
    assert "X" in msg
    assert "True" in msg
