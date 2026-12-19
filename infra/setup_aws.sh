#!/usr/bin/env bash
# Equivalente Bash de setup_aws.py — requer `awslocal` (pip install awscli-local)
# ou AWS CLI apontando para o LocalStack. Idempotente: pode rodar várias vezes.
set -euo pipefail

ENDPOINT="${AWS_ENDPOINT_URL:-http://localhost:4566}"
REGION="${AWS_REGION:-us-east-1}"

if command -v awslocal >/dev/null 2>&1; then
  declare -a AWS_CLI=(awslocal)
else
  declare -a AWS_CLI=(aws --endpoint-url "$ENDPOINT" --region "$REGION"
                      --access-key-id test --secret-access-key test)
fi

INGESTION_QUEUE="${SQS_INGESTION_QUEUE:-astro-ingestion-queue}"
NOTIFICATION_QUEUE="${SQS_NOTIFICATION_QUEUE:-astro-notification-queue}"
SNS_TOPIC="${SNS_TOPIC_NAME:-astro-events}"

create_queue_with_dlq() {
  local name="$1"
  local dlq_url dlq_arn redrive_policy
  dlq_url=$("${AWS_CLI[@]}" sqs create-queue --queue-name "${name}-dlq" \
             --query QueueUrl --output text)
  dlq_arn=$("${AWS_CLI[@]}" sqs get-queue-attributes --queue-url "$dlq_url" \
             --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)
  redrive_policy="{\"deadLetterTargetArn\":\"$dlq_arn\",\"maxReceiveCount\":\"3\"}"
  "${AWS_CLI[@]}" sqs create-queue --queue-name "$name" \
    --attributes "RedrivePolicy=$redrive_policy,VisibilityTimeout=60" \
    --query QueueUrl --output text
}

create_queue_with_dlq "$INGESTION_QUEUE"
echo "SQS  $INGESTION_QUEUE (+DLQ) OK"

NOTIFICATION_URL=$(create_queue_with_dlq "$NOTIFICATION_QUEUE")
echo "SQS  $NOTIFICATION_QUEUE (+DLQ) OK"

TOPIC_ARN=$("${AWS_CLI[@]}" sns create-topic --name "$SNS_TOPIC" \
             --query TopicArn --output text)
echo "SNS  $SNS_TOPIC: $TOPIC_ARN"

# Fila de inspeção separada: assinar a fila de notificação criaria um loop
# (cada alerta publicado voltaria como novo evento).
INSPECTION_QUEUE="${SQS_INSPECTION_QUEUE:-astro-sns-inspection-queue}"
INSPECTION_URL=$("${AWS_CLI[@]}" sqs create-queue --queue-name "$INSPECTION_QUEUE" \
                  --query QueueUrl --output text)
QUEUE_ARN=$("${AWS_CLI[@]}" sqs get-queue-attributes --queue-url "$INSPECTION_URL" \
             --attribute-names QueueArn --query 'Attributes.QueueArn' --output text)
"${AWS_CLI[@]}" sns subscribe --topic-arn "$TOPIC_ARN" --protocol sqs --endpoint "$QUEUE_ARN" >/dev/null
echo "SNS subscription -> $INSPECTION_QUEUE OK"
echo "Recursos prontos no LocalStack."
