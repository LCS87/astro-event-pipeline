import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.subscription import Topic


class SubscriptionCreate(BaseModel):
    user_id: uuid.UUID
    topic: Topic


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    topic: Topic
    is_active: bool
    created_at: datetime
