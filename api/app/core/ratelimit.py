"""Rate-limiter simples por IP usando Redis (contador + TTL de 60s).

Se o Redis estiver indisponível, a requisição é liberada (fail-open):
rate-limit não deve derrubar a API.
"""

import logging

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

_SKIP_PREFIXES = ("/health", "/docs", "/redoc", "/openapi.json")


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, redis_client, limit_per_minute: int = 60):
        super().__init__(app)
        self._redis = redis_client
        self._limit = limit_per_minute

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path.startswith(_SKIP_PREFIXES):
            return await call_next(request)
        try:
            key = f"ratelimit:{request.client.host if request.client else 'unknown'}"
            count = await self._redis.incr(key)
            if count == 1:
                await self._redis.expire(key, 60)
            if count > self._limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit excedido. Tente novamente em instantes."},
                )
        except Exception:  # noqa: BLE001 - fail-open de propósito
            logger.debug("Rate-limit indisponível (Redis fora do ar); liberando requisição.")
        return await call_next(request)
