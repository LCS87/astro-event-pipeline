"""Cria/atualiza as Lambdas e os gatilhos SQS via boto3 (LocalStack ou AWS real).

Idempotente: função existente recebe novo código/config; o event source
mapping só é criado se ainda não existir para aquela fila.

Uso:  python infra/deploy_lambdas.py        (requer `make package-lambdas`)

Env relevantes:
  AWS_ENDPOINT_URL   endpoint (default http://localhost:4566; vazio = AWS real)
  LAMBDA_ROLE_ARN    role de execução (default LocalStack; na AWS real é obrigatório)
  LAMBDA_RUNTIME     default python3.11
  DEPLOY_DATABASE_URL URL do Postgres vista de DENTRO do container da Lambda
                      (default postgresql://astro:astro@postgres:5432/astro_events)
  NASA_API_KEY, EMAIL_FROM  repassados ao ambiente das funções
"""

import os
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
REGION = os.environ.get("AWS_REGION", "us-east-1")
ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566") or None
ROLE = os.environ.get("LAMBDA_ROLE_ARN", "arn:aws:iam::000000000000:role/astro-lambda-role")
RUNTIME = os.environ.get("LAMBDA_RUNTIME", "python3.11")

# Dentro do container da Lambda, "localhost" é a própria Lambda: o endpoint
# tem de apontar para o serviço localstack; na AWS real não há endpoint.
LAMBDA_ENDPOINT = ""
if ENDPOINT:
    LAMBDA_ENDPOINT = os.environ.get(
        "LAMBDA_AWS_ENDPOINT_URL", ENDPOINT.replace("localhost", "localstack")
    )

FUNCTION_ENV = {
    "AWS_REGION": REGION,
    "SQS_INGESTION_QUEUE": os.environ.get("SQS_INGESTION_QUEUE", "astro-ingestion-queue"),
    "SQS_NOTIFICATION_QUEUE": os.environ.get("SQS_NOTIFICATION_QUEUE", "astro-notification-queue"),
    "SNS_TOPIC_NAME": os.environ.get("SNS_TOPIC_NAME", "astro-events"),
    "DATABASE_URL": os.environ.get(
        "DEPLOY_DATABASE_URL", "postgresql://astro:astro@postgres:5432/astro_events"
    ),
    "NASA_API_KEY": os.environ.get("NASA_API_KEY", "DEMO_KEY"),
    "EMAIL_FROM": os.environ.get("EMAIL_FROM", ""),
}
if LAMBDA_ENDPOINT:
    FUNCTION_ENV["AWS_ENDPOINT_URL"] = LAMBDA_ENDPOINT

FUNCTIONS = [
    {
        "name": "astro-ingestion-lambda",
        "handler": "ingestion_lambda.handler.handler",
        "zip": DIST / "astro-ingestion.zip",
        "queue_env": "SQS_INGESTION_QUEUE",
    },
    {
        "name": "astro-notification-lambda",
        "handler": "notification_lambda.handler.handler",
        "zip": DIST / "astro-notification.zip",
        "queue_env": "SQS_NOTIFICATION_QUEUE",
    },
]


def _client(service: str):
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name=REGION,
        aws_access_key_id="test" if ENDPOINT else None,
        aws_secret_access_key="test" if ENDPOINT else None,
    )


def _wait_active(lam, name: str) -> None:
    for _ in range(30):
        state = lam.get_function(FunctionName=name)["Configuration"].get("State")
        if state in (None, "Active"):
            return
        time.sleep(2)
    raise TimeoutError(f"Lambda {name} não ficou Active a tempo.")


def _ensure_function(lam, spec: dict) -> str:
    zip_bytes = spec["zip"].read_bytes()
    try:
        lam.get_function(FunctionName=spec["name"])
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        resp = lam.create_function(
            FunctionName=spec["name"],
            Runtime=RUNTIME,
            Role=ROLE,
            Handler=spec["handler"],
            Code={"ZipFile": zip_bytes},
            Timeout=120,
            MemorySize=512,
            Environment={"Variables": FUNCTION_ENV},
        )
        print(f"Lambda criada: {spec['name']}")
        return resp["FunctionArn"]
    lam.update_function_code(FunctionName=spec["name"], ZipFile=zip_bytes)
    _wait_active(lam, spec["name"])  # update de código precisa terminar antes do de config
    for _ in range(30):
        try:
            lam.update_function_configuration(
                FunctionName=spec["name"],
                Runtime=RUNTIME,
                Handler=spec["handler"],
                Timeout=120,
                MemorySize=512,
                Environment={"Variables": FUNCTION_ENV},
            )
            break
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ResourceConflictException":
                raise
            _wait_active(lam, spec["name"])
            time.sleep(2)
    _wait_active(lam, spec["name"])
    print(f"Lambda atualizada: {spec['name']}")
    return lam.get_function(FunctionName=spec["name"])["Configuration"]["FunctionArn"]


def _ensure_trigger(lam, sqs, spec: dict, function_arn: str) -> None:
    queue_name = FUNCTION_ENV[spec["queue_env"]]
    queue_url = sqs.get_queue_url(QueueName=queue_name)["QueueUrl"]
    queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    mappings = lam.list_event_source_mappings(FunctionName=spec["name"], EventSourceArn=queue_arn)[
        "EventSourceMappings"
    ]
    if mappings:
        print(f"  gatilho já existe: {queue_name}")
        return
    lam.create_event_source_mapping(
        FunctionName=function_arn, EventSourceArn=queue_arn, BatchSize=5
    )
    print(f"  gatilho criado: {queue_name} -> {spec['name']}")


def main() -> None:
    missing = [str(s["zip"]) for s in FUNCTIONS if not s["zip"].exists()]
    if missing:
        raise SystemExit(
            f"Zip(s) ausente(s): {missing}. Rode antes: python infra/package_lambdas.py"
        )
    lam = _client("lambda")
    sqs = _client("sqs")
    for spec in FUNCTIONS:
        arn = _ensure_function(lam, spec)
        _ensure_trigger(lam, sqs, spec, arn)
    print("OK. Lambdas deployadas com gatilhos SQS.")


if __name__ == "__main__":
    main()
