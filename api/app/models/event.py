import uuid
from datetime import UTC, date, datetime

from sqlalchemy import JSON, Date, DateTime, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AstronomicalEvent(Base):
    __tablename__ = "astronomical_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # ID na fonte externa (ex.: id do asteroide no NeoWs). Único quando presente.
    external_id: Mapped[str | None] = mapped_column(String(120), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)  # NASA_NEO | NASA_APOD
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    event_date: Mapped[date | None] = mapped_column(Date, index=True)
    # Payload bruto da NASA (JSON) para reprocessamento/futuras consultas.
    data: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )
