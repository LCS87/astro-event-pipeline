import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.subscription import Topic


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
    source: Topic | str = "NEO"


class TriggerIngestionResponse(BaseModel):
    status: str = "accepted"
    queue: str
    message_id: str | None = None
    detail: str = Field(default="")
    payload: dict = Field(default_factory=dict)
