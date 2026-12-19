"""Config das Lambdas via env vars — as mesmas chaves usadas pela API e pelo LocalStack."""

import os


def get(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


AWS_ENDPOINT_URL = (
    get("AWS_ENDPOINT_URL") or None
)  # None na AWS real; LocalStack: http://localhost:4566
AWS_REGION = get("AWS_REGION", "us-east-1")
SQS_NOTIFICATION_QUEUE = get("SQS_NOTIFICATION_QUEUE", "astro-notification-queue")
SNS_TOPIC_NAME = get("SNS_TOPIC_NAME", "astro-events")
NASA_API_KEY = get("NASA_API_KEY", "DEMO_KEY")
NASA_BASE_URL = get("NASA_BASE_URL", "https://api.nasa.gov")
DATABASE_URL = get("DATABASE_URL", "")
# Remetente do e-mail via SES (vazia = e-mail desativado; só SNS).
EMAIL_FROM = get("EMAIL_FROM", "")
