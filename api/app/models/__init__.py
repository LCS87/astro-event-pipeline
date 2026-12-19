"""Modelos SQLAlchemy. Importar este pacote registra todas as tabelas no metadata."""

from app.models.event import AstronomicalEvent
from app.models.notification import NotificationLog
from app.models.subscription import Subscription, Topic
from app.models.user import User

__all__ = [
    "AstronomicalEvent",
    "NotificationLog",
    "Subscription",
    "Topic",
    "User",
]
