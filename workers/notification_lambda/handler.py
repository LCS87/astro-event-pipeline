"""Lambda de notificação: lê a SQS, encontra assinantes do tópico no Postgres,
formata o alerta e publica no SNS (registrando cada envio em notification_logs).
"""

import json
import logging

from shared import config

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def format_message(event: dict) -> str:
    return (
        f"[ASTRO ALERT] {event.get('title', 'Evento astronômico')}\n"
        f"Fonte: {event.get('source', 'NASA')} | Data: {event.get('event_date') or 'n/a'}\n"
        f"Distância da Terra: {event.get('miss_distance_km') or 'n/a'} km\n"
        f"Potencialmente perigoso: {event.get('is_potentially_hazardous')}\n"
        f"Detalhes: {event.get('url') or 'n/a'}"
    )


def get_subscribers(topic: str) -> list[dict]:
    """Busca assinantes ativos do tópico. Sem DATABASE_URL (dev), retorna [].

    Em produção aponte DATABASE_URL para o Postgres; o lookup usa psycopg2,
    disponível no runtime empacotado da Lambda (ver workers/requirements.txt).
    """
    if not config.DATABASE_URL:
        logger.warning("DATABASE_URL não configurada; nenhum assinante consultado.")
        return []
    import psycopg2

    conn = psycopg2.connect(config.DATABASE_URL)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.user_id, u.email
                FROM subscriptions s JOIN users u ON u.id = s.user_id
                WHERE s.topic = %s AND s.is_active AND u.is_active
                """,
                (topic,),
            )
            return [{"user_id": str(uid), "email": email} for uid, email in cur.fetchall()]
    finally:
        conn.close()


def _publish_sns(message: str, subject: str = "Alerta astronômico") -> str:
    import boto3

    sns = boto3.client("sns", endpoint_url=config.AWS_ENDPOINT_URL, region_name=config.AWS_REGION)
    topic_arn = sns.create_topic(Name=config.SNS_TOPIC_NAME)["TopicArn"]
    return sns.publish(TopicArn=topic_arn, Subject=subject, Message=message)["MessageId"]


def _log_notification(user_id: str | None, message: str, status: str = "sent") -> None:
    if not config.DATABASE_URL:
        return
    import psycopg2

    conn = psycopg2.connect(config.DATABASE_URL)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO notification_logs (user_id, channel, status, message)"
                " VALUES (%s, 'SNS', %s, %s)",
                (user_id, status, message),
            )
        conn.commit()
    finally:
        conn.close()


def process_event(
    event: dict, subscribers: list[dict] | None = None, publish=_publish_sns, log=_log_notification
) -> dict:
    message = format_message(event)
    topic = event.get("topic", "NEO")
    targets = subscribers if subscribers is not None else get_subscribers(topic)
    if not targets:
        logger.info("Nenhum assinante para o tópico %s; alerta: %s", topic, event.get("title"))
        return {"notified": 0, "message": message}
    message_id = publish(message, subject=f"Alerta {topic}: {event.get('title', '')}"[:100])
    for target in targets:
        log(target.get("user_id"), message)
    logger.info(
        "SNS publicado (%s) para %s assinante(s) do tópico %s.", message_id, len(targets), topic
    )
    return {"notified": len(targets), "message_id": message_id, "message": message}


def _records(event: dict) -> list[dict]:
    if "Records" in event:
        return [json.loads(r["body"]) for r in event["Records"]]
    return [event]


def handler(event: dict, _context=None, **kwargs) -> dict:
    results = [process_event(record, **kwargs) for record in _records(event)]
    return {"statusCode": 200, "results": results}
