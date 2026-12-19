"""Lambda de ingestão: recebe o gatilho da SQS, busca a NASA e enfileira
um alerta por asteroide próximo na fila de notificação.

Agnóstica de ambiente: funciona na AWS real e no LocalStack; localmente é
invocada por workers/trigger_worker.py com um evento simulado.
"""

import json
import logging
import urllib.parse
import urllib.request
from collections.abc import Callable

from shared import config

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

FetchFunc = Callable[..., dict]
SendFunc = Callable[[dict], None]
PersistFunc = Callable[[dict], str | None]


def fetch_neo_today(api_key: str = config.NASA_API_KEY) -> dict:
    """Busca NEOs de hoje no NeoWs usando apenas a stdlib (zero deps na Lambda)."""
    query = urllib.parse.urlencode({"api_key": api_key})
    url = f"{config.NASA_BASE_URL}/neo/rest/v1/feed?{query}"
    with urllib.request.urlopen(url, timeout=20) as resp:  # noqa: S310 - URL fixa da NASA
        return json.loads(resp.read().decode())


def extract_events(payload: dict) -> list[dict]:
    """Achata o feed NeoWs ({near_earth_objects: {data: [neo, ...]}}) em alertas."""
    events: list[dict] = []
    for _day, neos in payload.get("near_earth_objects", {}).items():
        for neo in neos:
            approaches = neo.get("close_approach_data") or [{}]
            events.append(
                {
                    "topic": "NEO",
                    "source": "NASA_NEO",
                    "external_id": str(neo.get("id")),
                    "title": neo.get("name", "Asteroide sem nome"),
                    "event_date": approaches[0].get("close_approach_date"),
                    "miss_distance_km": approaches[0].get("miss_distance", {}).get("kilometers"),
                    "is_potentially_hazardous": neo.get("is_potentially_hazardous_asteroid"),
                    "url": neo.get("nasa_jpl_url"),
                }
            )
    return events


def _default_sender(message: dict) -> None:
    import boto3

    sqs = boto3.client(
        "sqs",
        endpoint_url=config.AWS_ENDPOINT_URL,
        region_name=config.AWS_REGION,
    )
    queue_url = sqs.get_queue_url(QueueName=config.SQS_NOTIFICATION_QUEUE)["QueueUrl"]
    sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(message))


def _default_persist(event: dict) -> str | None:
    """Persiste no Postgres; falha de banco não derruba o pipeline (só loga)."""
    try:
        from shared import db

        return db.upsert_event(event)
    except Exception:  # noqa: BLE001
        logger.exception(
            "Falha ao persistir evento %s; seguindo sem gravar.", event.get("external_id")
        )
        return None


def process_payload(
    payload: dict, send: SendFunc = _default_sender, persist: PersistFunc = _default_persist
) -> int:
    events = extract_events(payload)
    for event in events:
        try:
            event_id = persist(event)
        except Exception:  # noqa: BLE001 - banco fora não pode travar o pipeline
            logger.exception(
                "Falha ao persistir %s; enfileirando sem event_id.", event.get("external_id")
            )
            event_id = None
        send({**event, "event_id": event_id})
    logger.info("Ingestão concluída: %s alerta(s) persistido(s) e enfileirado(s).", len(events))
    return len(events)


def _records(event: dict) -> list[dict]:
    """Aceita evento SQS real ({Records: [...]}) ou invocação direta (simulador local)."""
    if "Records" in event:
        return [json.loads(r["body"]) for r in event["Records"]]
    return [event]


def handler(
    event: dict,
    _context=None,
    fetch: FetchFunc = fetch_neo_today,
    send: SendFunc = _default_sender,
    persist: PersistFunc = _default_persist,
) -> dict:
    enqueued = 0
    for record in _records(event):
        if record.get("action") not in (None, "fetch_nasa_data"):
            logger.warning("Ação desconhecida ignorada: %s", record.get("action"))
            continue
        # Payload inline (apenas para teste local/deploy via invocação direta;
        # mensagens da SQS de produção nunca trazem este campo).
        inline = record.get("payload")
        payload = inline if isinstance(inline, dict) and "near_earth_objects" in inline else fetch()
        enqueued += process_payload(payload, send=send, persist=persist)
    return {"statusCode": 200, "enqueued": enqueued}
