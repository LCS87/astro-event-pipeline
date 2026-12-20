"""Acesso ao Postgres pelas Lambdas (psycopg2, conexão curta por invocação).

Todas as funções retornam ``None``/``[]`` quando ``DATABASE_URL`` não está
configurada (dev local sem banco) e propagam erros reais de conexão —
quem chama decide se degrada (log + segue) ou falha a invocação.
"""

import json
import logging
import uuid
from datetime import UTC, date, datetime

from shared import config

logger = logging.getLogger(__name__)


def _connect():
    import psycopg2

    url = config.DATABASE_URL
    # Aceita a URL no formato SQLAlchemy (postgresql+psycopg2://) usada pela API.
    url = url.replace("postgresql+psycopg2://", "postgresql://", 1).replace(
        "postgres+psycopg2://", "postgresql://", 1
    )
    return psycopg2.connect(url)


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def upsert_event(event: dict) -> str | None:
    """Insere/atualiza o evento em ``astronomical_events`` (chave: external_id).

    Retorna o id do registro. Idempotente: reprocessar o mesmo asteroide
    atualiza a linha existente em vez de duplicar.
    """
    if not config.DATABASE_URL or not event.get("external_id"):
        return None
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO astronomical_events
                    (id, external_id, source, title, description, event_date, data, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (external_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    event_date = EXCLUDED.event_date,
                    data = EXCLUDED.data
                RETURNING id
                """,
                (
                    str(uuid.uuid4()),
                    str(event["external_id"]),
                    event.get("source", "NASA_NEO"),
                    event.get("title", "Sem título")[:255],
                    event.get("description"),
                    _parse_date(event.get("event_date")),
                    json.dumps(event),
                    datetime.now(UTC),
                ),
            )
            row = cur.fetchone()
        conn.commit()
        return str(row[0]) if row else None
    finally:
        conn.close()


def get_event_id(external_id: str | None) -> str | None:
    if not config.DATABASE_URL or not external_id:
        return None
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM astronomical_events WHERE external_id = %s", (str(external_id),)
            )
            row = cur.fetchone()
        return str(row[0]) if row else None
    finally:
        conn.close()


def get_subscribers(topic: str) -> list[dict]:
    """Usuários ativos com inscrição ativa no tópico."""
    if not config.DATABASE_URL:
        return []
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.user_id, u.email, u.phone
                FROM subscriptions s JOIN users u ON u.id = s.user_id
                WHERE s.topic = %s AND s.is_active AND u.is_active
                """,
                (topic,),
            )
            return [
                {"user_id": str(uid), "email": email, "phone": phone}
                for uid, email, phone in cur.fetchall()
            ]
    finally:
        conn.close()


def insert_notification_log(
    user_id: str | None,
    event_id: str | None,
    channel: str,
    status: str,
    message: str,
) -> None:
    if not config.DATABASE_URL:
        return
    conn = _connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO notification_logs
                    (id, user_id, event_id, channel, status, message, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    event_id,
                    channel,
                    status,
                    message,
                    datetime.now(UTC),
                ),
            )
        conn.commit()
    finally:
        conn.close()
