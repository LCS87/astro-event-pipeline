"""Lambda de ingestão: recebe o gatilho (SQS ou EventBridge agendado), busca dados
conforme ``source`` (NEO, APOD, SOLAR_FLARE, ECLIPSE), persiste cada evento no Postgres
e enfileira um alerta na fila de notificação.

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


def _fetch(path: str, params: dict, api_key: str = config.NASA_API_KEY) -> dict:
    query = urllib.parse.urlencode({**params, "api_key": api_key})
    url = f"{config.NASA_BASE_URL}{path}?{query}"
    with urllib.request.urlopen(url, timeout=20) as resp:  # noqa: S310 - URL fixa da NASA
        return json.loads(resp.read().decode())


def fetch_solar_flare(api_key: str = config.NASA_API_KEY) -> dict:
    """Busca flare solar recente da base da NASA/DONKI.

    O endpoint DONKI (Didnoton/KO) lista eventos de flare solar.
    Ajuste o path conforme a versão da API disponível.
    """
    return _fetch("/DONKI/solar_flare", {}, api_key)


def fetch_eclipse(api_key: str = config.NASA_API_KEY) -> dict:
    """Busca dados de eclipse solar/lunar.

    Esta implementação usa um placeholder de dados estruturados;
    substitua pelo endpoint real da NASA ou NOAA quando disponível.
    """
    return _fetch("/planetary/eclipse", {}, api_key)


def fetch_neo_today(api_key: str = config.NASA_API_KEY) -> dict:
    """Busca NEOs de hoje no NeoWs usando apenas a stdlib (zero deps na Lambda)."""
    return _fetch("/neo/rest/v1/feed", {}, api_key)


def fetch_apod(date: str | None = None, api_key: str = config.NASA_API_KEY) -> dict:
    """Busca a foto do dia (APOD); `date` YYYY-MM-DD opcional (default: hoje)."""
    return _fetch("/planetary/apod", {"date": date} if date else {}, api_key)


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


def extract_apod_event(payload: dict) -> dict:
    """Normaliza a APOD num alerta. external_id = APOD-<data> (único por dia,
    o que torna a reingestão do mesmo dia idempotente no Postgres)."""
    event_date = payload.get("date")
    return {
        "topic": "APOD",
        "source": "NASA_APOD",
        "external_id": f"APOD-{event_date}",
        "title": payload.get("title", "Foto astronômica do dia"),
        "description": payload.get("explanation"),
        "event_date": event_date,
        "miss_distance_km": None,
        "is_potentially_hazardous": None,
        "url": payload.get("hdurl") or payload.get("url"),
    }


def extract_solar_flare_event(payload: dict) -> dict:
    """Extrai dados de flare solar do payload.

    O formato do payload depende da fonte/alpha. Esta implementação
    normaliza campos mínimos esperados pelo resto do pipeline.
    """
    return {
        "topic": "SOLAR_FLARE",
        "source": "SOLAR_FLARE",
        "external_id": payload.get("external_id") or f"SOLAR_FLARE-{payload.get('id')}",
        "title": payload.get("title", "Flare solar detectado"),
        "description": payload.get("description"),
        "event_date": payload.get("event_date"),
        "miss_distance_km": None,
        "is_potentially_hazardous": payload.get("is_potentially_hazardous"),
        "url": payload.get("url"),
    }


def extract_eclipse_event(payload: dict) -> dict:
    """Extrai dados de eclipse do payload.

    Normaliza campos mínimos esperados pelo pipeline.
    """
    return {
        "topic": "ECLIPSE",
        "source": "ECLIPSE",
        "external_id": payload.get("external_id") or f"ECLIPSE-{payload.get('id')}",
        "title": payload.get("title", "Eclipse detectado"),
        "description": payload.get("description"),
        "event_date": payload.get("event_date"),
        "miss_distance_km": None,
        "is_potentially_hazardous": None,
        "url": payload.get("url"),
    }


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


def _persist_and_send(events: list[dict], send: SendFunc, persist: PersistFunc, label: str) -> int:
    for event in events:
        try:
            event_id = persist(event)
        except Exception:  # noqa: BLE001 - banco fora não pode travar o pipeline
            logger.exception(
                "Falha ao persistir %s; enfileirando sem event_id.", event.get("external_id")
            )
            event_id = None
        send({**event, "event_id": event_id})
    logger.info(
        "Ingestão %s concluída: %s alerta(s) persistido(s) e enfileirado(s).", label, len(events)
    )
    return len(events)


def process_payload(
    payload: dict, send: SendFunc = _default_sender, persist: PersistFunc = _default_persist
) -> int:
    """Processa o feed NeoWs (um alerta por asteroide)."""
    return _persist_and_send(extract_events(payload), send, persist, "NEO")


def process_apod_payload(
    payload: dict, send: SendFunc = _default_sender, persist: PersistFunc = _default_persist
) -> int:
    """Processa a APOD (um único alerta)."""
    return _persist_and_send([extract_apod_event(payload)], send, persist, "APOD")


def process_solar_flare_payload(
    payload: dict, send: SendFunc = _default_sender, persist: PersistFunc = _default_persist
) -> int:
    """Processa um evento de flare solar: extrai, persiste e enfileira."""
    return _persist_and_send(
        [extract_solar_flare_event(payload)], send=send, persist=persist, label="SOLAR_FLARE"
    )


def process_eclipse_payload(
    payload: dict, send: SendFunc = _default_sender, persist: PersistFunc = _default_persist
) -> int:
    """Processa um evento de eclipse: extrai, persiste e enfileira."""
    return _persist_and_send(
        [extract_eclipse_event(payload)], send=send, persist=persist, label="ECLIPSE"
    )


def _records(event: dict) -> list[dict]:
    """Aceita evento SQS real ({Records: [...]}) ou invocação direta (simulador local)."""
    if "Records" in event:
        return [json.loads(r["body"]) for r in event["Records"]]
    return [event]


def handler(
    event: dict,
    _context=None,
    fetch: FetchFunc = fetch_neo_today,
    fetch_apod_func: FetchFunc = fetch_apod,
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
        if isinstance(inline, dict) and "near_earth_objects" in inline:
            enqueued += process_payload(inline, send=send, persist=persist)
            continue
        if isinstance(inline, dict) and ("explanation" in inline or "hdurl" in inline):
            enqueued += process_apod_payload(inline, send=send, persist=persist)
            continue

        source = str(record.get("source", "NEO")).upper()
        if source in ("NEO", "ALL"):
            enqueued += process_payload(fetch(), send=send, persist=persist)
        if source in ("APOD", "ALL"):
            enqueued += process_apod_payload(
                fetch_apod_func(record.get("date")), send=send, persist=persist
            )
        if source == "SOLAR_FLARE":
            # Usa payload inline se fornecido; senão, busca via fetch_solar_flare
            payload = record.get("payload") or {}
            if payload and ("title" in payload or "description" in payload):
                enqueued += process_solar_flare_payload(payload, send=send, persist=persist)
            else:
                enqueued += process_solar_flare_payload(
                    fetch_solar_flare(), send=send, persist=persist
                )
        if source == "ECLIPSE":
            # Usa payload inline se fornecido; senão, busca via fetch_eclipse
            payload = record.get("payload") or {}
            if payload and ("title" in payload or "description" in payload):
                enqueued += process_eclipse_payload(payload, send=send, persist=persist)
            else:
                enqueued += process_eclipse_payload(
                    fetch_eclipse(), send=send, persist=persist
                )
        if source not in ("NEO", "APOD", "SOLAR_FLARE", "ECLIPSE", "ALL"):
            logger.warning("Fonte desconhecida ignorada: %s", source)
    return {"statusCode": 200, "enqueued": enqueued}
