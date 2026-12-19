"""Produtor SQS: a API apenas enfileira o gatilho e responde 202 (não bloqueia)."""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class QueueUnavailableError(RuntimeError):
    pass


class SQSQueueService:
    def __init__(self):
        self._settings = get_settings()
        self._client = None  # lazy: boto3 só é importado/conectado quando necessário

    @property
    def queue_name(self) -> str:
        return self._settings.sqs_ingestion_queue

    def _sqs(self):
        if self._client is None:
            import boto3

            self._client = boto3.client(
                "sqs",
                endpoint_url=self._settings.aws_endpoint_url,
                region_name=self._settings.aws_region,
                aws_access_key_id=self._settings.aws_access_key_id,
                aws_secret_access_key=self._settings.aws_secret_access_key,
            )
        return self._client

    def enqueue(self, payload: dict[str, Any]) -> str | None:
        """Envia a mensagem; retorna o MessageId. Se queue_enabled=False, só loga."""
        if not self._settings.queue_enabled:
            logger.info("[queue disabled] mensagem simulada: %s", payload)
            return None
        try:
            sqs = self._sqs()
            queue_url = sqs.get_queue_url(QueueName=self.queue_name)["QueueUrl"]
            resp = sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps(payload))
            return resp.get("MessageId")
        except Exception as exc:  # noqa: BLE001 - boto3 lança vários tipos
            raise QueueUnavailableError(
                f"SQS indisponível ({self.queue_name}). Subiu o LocalStack e rodou "
                f"`make init-aws`? Detalhe: {exc}"
            ) from exc

    def enqueue_trigger(self, action: str = "fetch_nasa_data", source: str = "NEO") -> dict:
        payload = {
            "action": action,
            "source": source,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        message_id = self.enqueue(payload)
        return {"queue": self.queue_name, "message_id": message_id, "payload": payload}
