from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.notification import NotificationLog

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("/logs")
def list_notification_logs(limit: int = 50, db: Session = Depends(get_db)) -> list[dict]:
    """Últimos alertas disparados pelo pipeline (auditoria/debug)."""
    logs = db.scalars(
        select(NotificationLog).order_by(NotificationLog.created_at.desc()).limit(limit)
    )
    return [
        {
            "id": str(log.id),
            "user_id": str(log.user_id) if log.user_id else None,
            "event_id": str(log.event_id) if log.event_id else None,
            "channel": log.channel,
            "status": log.status,
            "message": log.message,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]
