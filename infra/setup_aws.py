"""Cria os recursos AWS no LocalStack de forma idempotente (Windows-friendly).

Recursos:
  - astro-ingestion-queue    (API -> Lambda de ingestão)      + DLQ (maxReceiveCount=3)
  - astro-notification-queue (Lambda ingestão -> notificação) + DLQ (maxReceiveCount=3)
  - tópico SNS astro-events, com uma fila de inspeção assinada (NUNCA a fila de
    notificação: isso republicaria cada alerta como um novo evento, em loop)

Uso:  python infra/setup_aws.py   (LocalStack precisa estar no ar: make up)
Env:  AWS_ENDPOINT_URL (default http://localhost:4566), AWS_REGION, nomes via .env.example
"""

import json
import os

import boto3
from botocore.exceptions import ClientError

ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566")
REGION = os.environ.get("AWS_REGION", "us-east-1")
INGESTION_QUEUE = os.environ.get("SQS_INGESTION_QUEUE", "astro-ingestion-queue")
NOTIFICATION_QUEUE = os.environ.get("SQS_NOTIFICATION_QUEUE", "astro-notification-queue")
SNS_TOPIC = os.environ.get("SNS_TOPIC_NAME", "astro-events")
INSPECTION_QUEUE = os.environ.get("SQS_INSPECTION_QUEUE", "astro-sns-inspection-queue")


def _client(service: str):
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name=REGION,
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


def _ensure_queue(sqs, name: str) -> str:
    """Cria a fila principal apontando para a sua DLQ (<nome>-dlq). Idempotente."""
    dlq_url = sqs.create_queue(QueueName=f"{name}-dlq")["QueueUrl"]
    dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"][
        "QueueArn"
    ]
    redrive = json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": 3})
    try:
        return sqs.create_queue(
            QueueName=name, Attributes={"RedrivePolicy": redrive, "VisibilityTimeout": "60"}
        )["QueueUrl"]
    except ClientError as exc:  # fila já existe com atributos diferentes (re-run)
        if exc.response["Error"]["Code"] == "QueueAlreadyExists":
            return sqs.get_queue_url(QueueName=name)["QueueUrl"]
        raise


def _ensure_topic(sns, name: str) -> str:
    return sns.create_topic(Name=name)["TopicArn"]


def _subscribe(sns, topic_arn: str, queue_url: str, sqs) -> str:
    queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    sub = sns.subscribe(TopicArn=topic_arn, Protocol="sqs", Endpoint=queue_arn)
    return sub["SubscriptionArn"]


def main() -> None:
    sqs = _client("sqs")
    sns = _client("sns")

    ingestion_url = _ensure_queue(sqs, INGESTION_QUEUE)
    print(f"SQS  {INGESTION_QUEUE}: {ingestion_url} (+DLQ)")

    notification_url = _ensure_queue(sqs, NOTIFICATION_QUEUE)
    print(f"SQS  {NOTIFICATION_QUEUE}: {notification_url} (+DLQ)")

    topic_arn = _ensure_topic(sns, SNS_TOPIC)
    print(f"SNS  {SNS_TOPIC}: {topic_arn}")

    inspection_url = sqs.create_queue(QueueName=INSPECTION_QUEUE)["QueueUrl"]
    print(f"SQS  {INSPECTION_QUEUE}: {inspection_url} (assinada no SNS p/ inspeção)")
    sub_arn = _subscribe(sns, topic_arn, inspection_url, sqs)
    print(f"SNS subscription -> {INSPECTION_QUEUE}: {sub_arn}")
    print("OK. Recursos prontos no LocalStack.")


if __name__ == "__main__":
    main()
