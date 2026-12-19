"""Lambda de notificação: lê a SQS, encontra assinantes do tópico no Postgres,
publica o alerta no SNS, envia e-mail via SES (se EMAIL_FROM configurado) e
registra cada envio em ``notification_logs`` com o ``event_id`` resolvido.
"""

import json
import logging
from collections.abc import Callable

from shared import config
from shared import db as shared_db

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

PublishFunc = Callable[..., str]
EmailFunc = Callable[[str, str, str], None]  # (para, assunto, corpo)
LogFunc = Callable[..., None]  # (user_id, event_id, channel, status, message)


def format_message(event: dict) -> str:
    lines = [
        f"[ASTRO ALERT] {event.get('title', 'Evento astronômico')}",
        f"Fonte: {event.get('source', 'NASA')} | Data: {event.get('event_date') or 'n/a'}",
        f"Distância da Terra: {event.get('miss_distance_km') or 'n/a'} km",
        f"Potencialmente perigoso: {event.get('is_potentially_hazardous')}",
    ]
    if event.get("description"):  # APOD traz a explicação; NEO não
        description = str(event["description"])
        lines.append(description if len(description) <= 500 else description[:497] + "...")
    lines.append(f"Detalhes: {event.get('url') or 'n/a'}")
    return "\n".join(lines)


def get_subscribers(topic: str) -> list[dict]:
    """Assinantes ativos do tópico (degrada para [] se o banco estiver fora)."""
    try:
        return shared_db.get_subscribers(topic)
    except Exception:  # noqa: BLE001
        logger.exception("Falha ao consultar assinantes do tópico %s; seguindo sem eles.", topic)
        return []


def resolve_event_id(event: dict) -> str | None:
    if event.get("event_id"):
        return str(event["event_id"])
    try:
        return shared_db.get_event_id(event.get("external_id"))
    except Exception:  # noqa: BLE001
        logger.exception("Falha ao resolver event_id de %s.", event.get("external_id"))
        return None


def _publish_sns(message: str, subject: str = "Alerta astronômico") -> str:
    import boto3

    sns = boto3.client("sns", endpoint_url=config.AWS_ENDPOINT_URL, region_name=config.AWS_REGION)
    topic_arn = sns.create_topic(Name=config.SNS_TOPIC_NAME)["TopicArn"]
    return sns.publish(TopicArn=topic_arn, Subject=subject, Message=message)["MessageId"]


def _send_email_ses(to: str, subject: str, body: str) -> None:
    import boto3

    ses = boto3.client("ses", endpoint_url=config.AWS_ENDPOINT_URL, region_name=config.AWS_REGION)
    ses.send_email(
        Source=config.EMAIL_FROM,
        Destination={"ToAddresses": [to]},
        Message={
            "Subject": {"Data": subject},
            "Body": {"Text": {"Data": body}},
        },
    )


def _log_notification(
    user_id: str | None, event_id: str | None, channel: str, status: str, message: str
) -> None:
    try:
        shared_db.insert_notification_log(user_id, event_id, channel, status, message)
    except Exception:  # noqa: BLE001 - log de auditoria nunca derruba a notificação
        logger.exception("Falha ao gravar notification_log (user=%s).", user_id)


def process_event(
    event: dict,
    subscribers: list[dict] | None = None,
    publish: PublishFunc = _publish_sns,
    send_email: EmailFunc = _send_email_ses,
    log: LogFunc = _log_notification,
) -> dict:
    # Guarda anti-loop: envelope SNS entregue numa fila não é um evento novo.
    if event.get("Type") == "Notification" and "Message" in event:
        logger.info("Envelope SNS ignorado (origem: %s).", event.get("TopicArn"))
        return {"notified": 0, "skipped": "sns-envelope"}
    message = format_message(event)
    topic = event.get("topic", "NEO")
    subject = f"Alerta {topic}: {event.get('title', '')}"[:100]
    targets = subscribers if subscribers is not None else get_subscribers(topic)
    if not targets:
        logger.info("Nenhum assinante para o tópico %s; alerta: %s", topic, event.get("title"))
        return {"notified": 0, "message": message}

    event_id = resolve_event_id(event)
    try:
        message_id = publish(message, subject=subject)
    except Exception:
        for target in targets:
            log(target.get("user_id"), event_id, "SNS", "failed", message)
        raise  # SQS faz retry; após maxReceiveCount a mensagem vai para a DLQ

    sent = 0
    for target in targets:
        log(target.get("user_id"), event_id, "SNS", "sent", message)
        sent += 1
        if config.EMAIL_FROM and target.get("email"):
            try:
                send_email(target["email"], subject, message)
                log(target.get("user_id"), event_id, "EMAIL", "sent", message)
            except Exception:  # noqa: BLE001
                log(target.get("user_id"), event_id, "EMAIL", "failed", message)
                logger.exception("Falha ao enviar e-mail para %s.", target["email"])

    logger.info("SNS publicado (%s) para %s assinante(s) do tópico %s.", message_id, sent, topic)
    return {"notified": sent, "message_id": message_id, "event_id": event_id, "message": message}


def _records(event: dict) -> list[dict]:
    if "Records" in event:
        return [json.loads(r["body"]) for r in event["Records"]]
    return [event]


def handler(event: dict, _context=None, **kwargs) -> dict:
    results = [process_event(record, **kwargs) for record in _records(event)]
    return {"statusCode": 200, "results": results}
