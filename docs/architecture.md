# Arquitetura

```mermaid
flowchart LR
    U[Usuário / cliente] -->|POST /events/trigger-ingestion<br/>202 Accepted| API[FastAPI]
    U -->|CRUD users/subscriptions| API
    API -->|cache 1h + rate-limit| REDIS[(Redis)]
    API --> DB[(PostgreSQL)]
    API -->|SQS astro-ingestion-queue| SQS1[SQS ingestão<br/>+ DLQ]
    SQS1 --> L1[Lambda ingestão<br/>workers/ingestion_lambda]
    L1 -->|NASA NeoWs| NASA[NASA API]
    L1 -->|SQS astro-notification-queue| SQS2[SQS notificação<br/>+ DLQ]
    SQS2 --> L2[Lambda notificação<br/>workers/notification_lambda]
    L2 -->|consulta assinantes| DB
    L2 -->|SNS astro-events| SNS[SNS]
    SNS -->|inscrição SQS de inspeção<br/>(fila separada, anti-loop)| SQSI[SQS astro-sns-inspection-queue]
    L2 -->|registra envio| DB
```

## Fluxo assíncrono

1. O cliente chama `POST /api/v1/events/trigger-ingestion`. A API **não** consulta a
   NASA: enfileira `{"action": "fetch_nasa_data", ...}` na SQS e responde `202`.
2. A Lambda de ingestão consome a fila, busca os asteroides próximos (NeoWs),
   normaliza cada objeto e enfileira um alerta por evento.
3. A Lambda de notificação consome a segunda fila, busca no Postgres os usuários
   com inscrição ativa no tópico (`NEO`, `APOD`, ...), formata a mensagem,
   publica no SNS e grava cada envio em `notification_logs`.
4. Mensagens que falharem 3x vão para a DLQ (`<fila>-dlq`) — visível no LocalStack.

## Decisões

- **Handlers agnósticos**: as Lambdas são funções puras (`handler(event, context)`)
  com funções injetáveis de fetch/send/publish. Localmente são invocadas por
  `workers/trigger_worker.py`; na AWS real, o mesmo código roda como Lambda.
- **Fail-open no Redis**: cache e rate-limiter degradam sem derrubar a API.
- **Alembic em produção**: `create_all` no startup é só conveniência de dev —
  o caminho oficial é `api/migrations/` + `alembic upgrade head`.
