import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    external_id: str | None
    source: str
    title: str
    description: str | None
    event_date: date | None
    created_at: datetime


class TriggerIngestionRequest(BaseModel):
    action: str = "fetch_nasa_data"
    # Fontes que o worker de ingestão sabe buscar hoje (ALL = NEO + APOD).
    source: Literal["NEO", "APOD", "ALL"] = "NEO"


class TriggerIngestionResponse(BaseModel):
    status: str = "accepted"
    queue: str
    message_id: str | None = None
    detail: str = Field(default="")
    payload: dict = Field(default_factory=dict)
