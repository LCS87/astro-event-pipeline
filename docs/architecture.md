# Arquitetura

```mermaid
flowchart LR
    U[Usuário admin / cliente] -->|POST /events/trigger-ingestion 🔒 admin<br/>202 Accepted| API[FastAPI]
    U -->|CRUD users/subscriptions 🔒 JWT| API
    EB[EventBridge<br/>cron diário] -->|input {source: ALL}| L1
    API -->|cache 1h + rate-limit| REDIS[(Redis)]
    API --> DB[(PostgreSQL)]
    API -->|SQS astro-ingestion-queue| SQS1[SQS ingestão<br/>+ DLQ]
    SQS1 --> L1[Lambda ingestão<br/>workers/ingestion_lambda]
    L1 -->|NASA NeoWs + APOD| NASA[NASA API]
    L1 -->|persiste evento (upsert)| DB
    L1 -->|SQS astro-notification-queue| SQS2[SQS notificação<br/>+ DLQ]
    SQS2 --> L2[Lambda notificação<br/>workers/notification_lambda]
    L2 -->|consulta assinantes| DB
    L2 -->|SNS astro-events| SNS[SNS]
    SNS -->|inscrição SQS de inspeção<br/>(fila separada, anti-loop)| SQSI[SQS astro-sns-inspection-queue]
    L2 -->|registra envio| DB
```

## Fluxo assíncrono

1. Um **admin** chama `POST /api/v1/events/trigger-ingestion` (JWT, role `admin`).
   A API **não** consulta a NASA: enfileira `{"action": "fetch_nasa_data", "source": ...}`
   na SQS e responde `202`. O mesmo payload também pode chegar pelo **EventBridge**
   agendado (`make schedule-ingestion`, cron diário por padrão) — sem API e sem fila.
2. A Lambda de ingestão (via SQS ou EventBridge) busca NeoWs e/ou APOD conforme
   `source` (`NEO` | `APOD` | `ALL`), persiste cada evento com upsert idempotente
   (`external_id`; APOD usa `APOD-<data>`) e enfileira um alerta por evento.
3. A Lambda de notificação consome a segunda fila, busca no Postgres os usuários
   com inscrição ativa no tópico (`NEO`, `APOD`, ...), formata a mensagem,
   publica no SNS, envia e-mail via SES se configurado e grava cada envio em
   `notification_logs` com `event_id` (falha de publish → log `failed` + retry/DLQ).
4. Mensagens que falharem 3x vão para a DLQ (`<fila>-dlq`) — visível no LocalStack.

## Autenticação

- Login emite **access token (1h)** + **refresh token (7d)**; `POST /auth/refresh`
  rotaciona o par. Os dois têm claim `type` distinta e não se substituem.
- A role (`user` | `admin`) é lida do **banco a cada requisição** — promover um
  usuário (`UPDATE users SET role='admin'`) vale imediatamente, sem novo login.
  Apenas admins disparam a ingestão manual; o agendamento dispensa token.

## Decisões

- **Handlers agnósticos**: as Lambdas são funções puras (`handler(event, context)`)
  com funções injetáveis de fetch/send/publish. Localmente são invocadas por
  `workers/trigger_worker.py`; na AWS real, o mesmo código roda como Lambda.
- **Fail-open no Redis**: cache e rate-limiter degradam sem derrubar a API.
- **Alembic em produção**: `create_all` no startup é só conveniência de dev —
  o caminho oficial é `api/migrations/` + `alembic upgrade head`.
