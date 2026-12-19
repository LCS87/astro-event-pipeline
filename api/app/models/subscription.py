import enum
import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Topic(str, enum.Enum):  # noqa: UP042 - str+Enum é o padrão p/ Enum do SQLAlchemy/Pydantic
    """Tópicos de interesse que um usuário pode assinar."""

    NEO = "NEO"  # Near-Earth Objects / asteroides próximos (NASA NeoWs)
    APOD = "APOD"  # Astronomy Picture of the Day
    SOLAR_FLARE = "SOLAR_FLARE"  # erupções solares (futuro)
    ECLIPSE = "ECLIPSE"  # eclipses (futuro)


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    topic: Mapped[Topic] = mapped_column(Enum(Topic, native_enum=False), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="subscriptions")  # noqa: F821
