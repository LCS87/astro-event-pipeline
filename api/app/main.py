from contextlib import asynccontextmanager

import redis.asyncio as async_redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import init_db
from app.core.ratelimit import RateLimitMiddleware
from app.routers import alerts, auth, events, health, notifications, subscriptions, users

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description=(
        "Alertas assíncronos de eventos astronômicos: FastAPI -> SQS -> "
        "Lambda de ingestão (NASA) -> SQS -> Lambda de notificação -> SNS."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # dev apenas
    allow_methods=["*"],
    allow_headers=["*"],
)
# Rate-limit por IP via Redis (fail-open se o Redis cair).
_redis_client = async_redis.from_url(settings.redis_url, decode_responses=True)
app.add_middleware(
    RateLimitMiddleware, redis_client=_redis_client, limit_per_minute=settings.rate_limit_per_minute
)

app.include_router(health.router)
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(users.router, prefix=settings.api_v1_prefix)
app.include_router(notifications.router, prefix=settings.api_v1_prefix)
app.include_router(subscriptions.router, prefix=settings.api_v1_prefix)
app.include_router(events.router, prefix=settings.api_v1_prefix)
app.include_router(alerts.router, prefix=settings.api_v1_prefix)
