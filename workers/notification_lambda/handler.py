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
EnsureSMSFunc = Callable[[str, str], None]  # (sns_client, phone) — idempotent subscription ensure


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


def _publish_sns(message: str, subject: str = "Alerta astronômico", sns_client=None) -> str:
    import boto3

    _sns = sns_client or boto3.client(
        "sns", endpoint_url=config.AWS_ENDPOINT_URL, region_name=config.AWS_REGION
    )
    topic_arn = _sns.create_topic(Name=config.SNS_TOPIC_NAME)["TopicArn"]
    return _sns.publish(TopicArn=topic_arn, Subject=subject, Message=message)["MessageId"]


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


def _get_topic_arn(sns_client) -> str:
    """Cria o tópico se não existir e retorna o ARN."""
    try:
        topic_arn = sns_client.create_topic(Name=config.SNS_TOPIC_NAME)["TopicArn"]
    except Exception:
        # Em alguns ambientes o tópico já existe; tentamos obter o ARN de lista.
        subs = sns_client.list_topics(Prefix=config.SNS_TOPIC_NAME)
        if subs.get("Topics"):
            topic_arn = subs["Topics"][0]["TopicArn"]
        else:
            raise
    return topic_arn


def ensure_sms_subscription(sns_client, phone: str) -> None:
    """Inscreve o número de SMS no tópico de forma idempotente.

    - Lista subscrições existentes do tópico com Protocol="sms"
    - Se já existir uma com Endpoint==phone, nada faz (idempotente)
    - Caso contrário, cria nova subscrição Protocol="sms", Endpoint=phone
    """
    topic_arn = _get_topic_arn(sns_client)
    # Lista subscrições existentes no tópico
    existing = sns_client.list_subscriptions_by_topic(TopicArn=topic_arn)[
        "Subscriptions"
    ]
    # Já tem esta inscrição SMS para este número?
    for sub in existing:
        if sub.get("Protocol") == "sms" and sub.get("Endpoint") == phone:
            return  # já inscrito — idempotente
    # Cria nova inscrição SMS
    sns_client.subscribe(TopicArn=topic_arn, Protocol="sms", Endpoint=phone)


def process_event(
    event: dict,
    subscribers: list[dict] | None = None,
    publish: PublishFunc = _publish_sns,
    send_email: EmailFunc = _send_email_ses,
    log: LogFunc = _log_notification,
    sns_client=None,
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
    import boto3

    # Cria cliente SNS (injeção de dependência para testes; síncrona, sem await).
    _sns = sns_client or boto3.client(
        "sns", endpoint_url=config.AWS_ENDPOINT_URL, region_name=config.AWS_REGION
    )
    # Garante inscrição SMS para assinantes que têm número de telefone.
    for target in targets:
        phone = target.get("phone")
        if phone:
            ensure_sms_subscription(_sns, phone)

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
