"""Testes das Lambdas com funções puras e senders falsos (sem AWS, sem rede)."""

from ingestion_lambda.handler import extract_events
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


def test_ingestion_handler_sends_to_notification_queue():
    sent = []
    result = ingestion_handler(
        {"action": "fetch_nasa_data"},
        fetch=lambda: NEO_FEED,
        send=sent.append,
    )
    assert result["enqueued"] == 1
    assert sent[0]["title"] == "99942 Apophis"


def test_ingestion_handler_accepts_sqs_record_format():
    import json

    event = {"Records": [{"body": json.dumps({"action": "fetch_nasa_data"})}]}
    sent = []
    result = ingestion_handler(event, fetch=lambda: NEO_FEED, send=sent.append)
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
    result = notification_handler(
        event,
        subscribers=[{"user_id": "u1", "email": "a@b.com"}],
        publish=lambda msg, subject="": published.append(msg) or "msg-1",
        log=lambda uid, msg: None,
    )
    assert result["results"][0]["notified"] == 1
    assert "99942 Apophis" in published[0]


def test_format_message_mentions_hazardous_flag():
    msg = format_message({"title": "X", "is_potentially_hazardous": True})
    assert "X" in msg
    assert "True" in msg
