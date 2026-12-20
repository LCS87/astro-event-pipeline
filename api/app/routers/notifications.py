"""Painel de histórico de notificações.

- `GET /api/v1/notifications/` — lista logs de notificação (admin apenas).
- Filtros opcionais: user_id, channel, status.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_admin_user
from app.models.event import AstronomicalEvent
from app.models.notification import NotificationLog

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "/",
    status_code=200,
    dependencies=[Depends(get_current_admin_user)],
)
def list_notifications(
    user_id: str | None = Query(
        None, description="Filtrar por ID de usuário (UUID string)"
    ),
    channel: str | None = Query(
        None, description="Filtrar por canal (SNS, EMAIL, etc.)"
    ),
    status: str | None = Query(
        None, description="Filtrar por status (sent, failed, etc.)"
    ),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Retorna logs de notificação. Apenas admin pode acessar.

    Cada item contém: id, user_id, event_id, channel, status, message, created_at.
    O event_id pode ser vinculado a um AstronomicalEvent.
    """
    query = select(NotificationLog)

    if user_id is not None:
        query = query.where(NotificationLog.user_id == user_id)
    if channel is not None:
        query = query.where(NotificationLog.channel == channel)
    if status is not None:
        query = query.where(NotificationLog.status == status)

    # Ordenado do mais recente para o mais antigo
    query = query.order_by(NotificationLog.created_at.desc())

    result = db.execute(query)
    logs = result.scalars().all()

    enriched = []
    for log in logs:
        item = {
            "id": str(log.id),
            "user_id": str(log.user_id) if log.user_id else None,
            "event_id": str(log.event_id) if log.event_id else None,
            "channel": log.channel,
            "status": log.status,
            "message": log.message,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        # Tenta carregar o título do evento associado
        if log.event_id is not None:
            event = db.get(AstronomicalEvent, log.event_id)
            if event is not None:
                item["event_title"] = event.title
                item["event_source"] = event.source
            else:
                item["event_title"] = None
                item["event_source"] = None
        else:
            item["event_title"] = None
            item["event_source"] = None
        enriched.append(item)

    return enriched
