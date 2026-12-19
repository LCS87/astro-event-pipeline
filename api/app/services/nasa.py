"""Cliente NASA Open APIs (APOD + NeoWs) com cache Redis de 1h.

Docs: https://api.nasa.gov — a chave DEMO_KEY funciona, mas tem limites baixos.
"""

from typing import Any

import httpx

from app.core.config import get_settings
from app.services.cache import RedisCache


class NASAUnavailableError(RuntimeError):
    pass


class NASAClient:
    def __init__(self, cache: RedisCache | None = None, client: httpx.Client | None = None):
        self._settings = get_settings()
        self._cache = cache or RedisCache(default_ttl=self._settings.cache_ttl_seconds)
        self._client = client or httpx.Client(timeout=15.0)

    def _get(self, path: str, params: dict[str, Any], cache_key: str) -> dict:
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            resp = self._client.get(
                f"{self._settings.nasa_base_url}{path}",
                params={**params, "api_key": self._settings.nasa_api_key},
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            raise NASAUnavailableError(f"NASA API indisponível: {exc}") from exc
        self._cache.set(cache_key, data)
        return data

    def get_apod(self, date: str | None = None) -> dict:
        """Astronomy Picture of the Day. `date` no formato YYYY-MM-DD (opcional)."""
        params = {"date": date} if date else {}
        return self._get("/planetary/apod", params, f"nasa:apod:{date or 'today'}")

    def get_neo_today(self) -> dict:
        """Near-Earth Objects com aproximação hoje (NeoWs feed, janela de 1 dia)."""
        return self._get("/neo/rest/v1/feed", {}, "nasa:neo:today")
