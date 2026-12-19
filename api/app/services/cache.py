"""Cache JSON sobre Redis com fail-open: se o Redis cair, a API segue sem cache."""

import json
import logging
from typing import Any

import redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class RedisCache:
    def __init__(self, url: str | None = None, default_ttl: int = 3600):
        settings = get_settings()
        self._ttl = default_ttl
        self._client = redis.Redis.from_url(
            url or settings.redis_url, decode_responses=True, socket_connect_timeout=2
        )

    @property
    def client(self) -> redis.Redis:
        return self._client

    def get(self, key: str) -> Any | None:
        try:
            raw = self._client.get(key)
            return json.loads(raw) if raw else None
        except Exception:  # noqa: BLE001
            logger.debug("Cache get falhou para %s; seguindo sem cache.", key)
            return None

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        try:
            self._client.setex(key, ttl or self._ttl, json.dumps(value, default=str))
        except Exception:  # noqa: BLE001
            logger.debug("Cache set falhou para %s; ignorando.", key)


def get_cache() -> RedisCache:
    return RedisCache()
