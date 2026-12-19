"""Agenda a ingestão no EventBridge: regra -> Lambda de ingestão (idempotente).

A regra invoca astro-ingestion-lambda com o input
``{"action": "fetch_nasa_data", "source": "$SCHEDULE_SOURCE"}`` no horário
configurado — sem passar por API/SQS, o agendador é o próprio "cliente".

Uso (depois de `make deploy-lambdas`):
    python infra/schedule_ingestion.py

Env:
  SCHEDULE_EXPRESSION  rate(1 days) | cron(0 12 * * ? *) ... (default cron(0 12 * * ? *))
  SCHEDULE_SOURCE      NEO | APOD | ALL (default ALL)
  SCHEDULE_NAME        default astro-daily-ingestion
  AWS_ENDPOINT_URL     LocalStack (default http://localhost:4566; vazio = AWS real)
"""

import json
import os

import boto3
from botocore.exceptions import ClientError

REGION = os.environ.get("AWS_REGION", "us-east-1")
ENDPOINT = os.environ.get("AWS_ENDPOINT_URL", "http://localhost:4566") or None
RULE_NAME = os.environ.get("SCHEDULE_NAME", "astro-daily-ingestion")
EXPRESSION = os.environ.get("SCHEDULE_EXPRESSION", "cron(0 12 * * ? *)")
SOURCE = os.environ.get("SCHEDULE_SOURCE", "ALL").upper()
FUNCTION_NAME = os.environ.get("INGESTION_FUNCTION_NAME", "astro-ingestion-lambda")


def _client(service: str):
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name=REGION,
        aws_access_key_id="test" if ENDPOINT else None,
        aws_secret_access_key="test" if ENDPOINT else None,
    )


def main() -> None:
    events = _client("events")
    lam = _client("lambda")

    function_arn = lam.get_function(FunctionName=FUNCTION_NAME)["Configuration"]["FunctionArn"]
    rule_arn = events.put_rule(
        Name=RULE_NAME,
        ScheduleExpression=EXPRESSION,
        State="ENABLED",
        Description="Ingestão diária de eventos astronômicos (NeoWs + APOD)",
    )["RuleArn"]
    print(f"Regra {RULE_NAME}: {EXPRESSION} -> {rule_arn}")

    payload = json.dumps({"action": "fetch_nasa_data", "source": SOURCE})
    events.put_targets(
        Rule=RULE_NAME,
        Targets=[{"Id": "astro-ingestion-target", "Arn": function_arn, "Input": payload}],
    )
    print(f"Alvo {FUNCTION_NAME} com input source={SOURCE}")

    # EventBridge precisa de permissão explícita para invocar a Lambda.
    statement_id = "astro-eventbridge-invoke"
    try:
        lam.add_permission(
            FunctionName=FUNCTION_NAME,
            StatementId=statement_id,
            Action="lambda:InvokeFunction",
            Principal="events.amazonaws.com",
            SourceArn=rule_arn,
        )
        print(f"Permissão {statement_id} concedida a events.amazonaws.com")
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ResourceConflictException":
            print(f"Permissão {statement_id} já existia")
        else:
            raise
    print("OK. Agendamento ativo.")


if __name__ == "__main__":
    main()
