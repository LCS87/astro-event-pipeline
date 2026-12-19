# astro-event-pipeline

API assíncrona de alertas de eventos astronômicos — **FastAPI + PostgreSQL + Redis + SQS/SNS (LocalStack) + Lambdas**.

Um usuário assina tópicos de interesse (`NEO` — asteroides próximos, `APOD` — foto do dia, ...).
O pipeline busca dados reais da NASA, encontra os assinantes e publica alertas via SNS,
sem nunca travar a API síncrona. Diagrama e decisões: [`docs/architecture.md`](docs/architecture.md).

## Stack

| Camada | Tecnologia |
| --- | --- |
| API síncrona | FastAPI (Python 3.12) + Uvicorn |
| Banco | PostgreSQL 16 + SQLAlchemy 2.0 + Alembic |
| Cache / rate-limit | Redis 7 (TTL 1h na NASA, fail-open) |
| Fila / pub-sub | SQS + SNS via LocalStack 3.8 (DLQs configuradas) |
| Workers | Lambdas Python agnósticas (rodam na AWS ou via simulador local) |
| Dados externos | NASA Open APIs (NeoWs + APOD) |
| Infra local | Docker Compose — um comando sobe tudo |

## Quickstart (um comando)

Pré-requisitos: Docker + Docker Compose. Opcional: chave gratuita em [api.nasa.gov](https://api.nasa.gov)
(sem ela, `DEMO_KEY` funciona com limites baixos).

```bash
cp .env.example .env        # ajuste NASA_API_KEY se quiser
make up                     # API + Postgres + Redis + LocalStack
python infra/setup_aws.py   # cria filas SQS (+DLQ), tópico SNS e assinatura (idempotente)
make package-lambdas        # empacota dist/*.zip com wheel Linux (manylinux cp311)
make deploy-lambdas         # cria/atualiza as Lambdas + gatilhos SQS (LocalStack ou AWS)
make schedule-ingestion     # agenda a ingestão diária no EventBridge (cron 12h UTC, source=ALL)
```

Depois (escritas exigem JWT — registro é público, o resto não):

```bash
curl localhost:8000/health
# crie um usuário, faça login e assine um tópico
curl -X POST localhost:8000/api/v1/users/ -H 'Content-Type: application/json' \
  -d '{"name":"Ada","email":"ada@example.com","password":"segredo123"}'
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login \
  -d 'username=ada@example.com&password=segredo123' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -X POST localhost:8000/api/v1/subscriptions/ -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"user_id":"<uuid>","topic":"NEO"}'
# dispare a ingestão assíncrona (202 — só admin; promova com UPDATE users SET role='admin')
make trigger TOKEN=$TOKEN
# confira: evento persistido e alerta logado com event_id
curl localhost:8000/api/v1/events/
curl localhost:8000/api/v1/alerts/logs
# ou rode os workers localmente (simulam o trigger das Lambdas)
python workers/trigger_worker.py --dry-run        # só busca na NASA e imprime os alertas
python workers/trigger_worker.py                    # envia para a SQS de notificação
python workers/trigger_worker.py --notification     # publica um alerta de exemplo no SNS
```

Documentação interativa da API: <http://localhost:8000/docs>

> No Windows, use Git Bash/WSL para o `Makefile` e o `setup_aws.sh`, ou rode os
> comandos `docker compose`/`python` equivalentes (o `setup_aws.py` é o caminho principal).

## Endpoints

| Método | Rota | Descrição |
| --- | --- | --- |
| GET | `/health` | Healthcheck (usado pelo Docker) |
| POST | `/api/v1/auth/login` | Login OAuth2 (`username`=e-mail) → access (1h) + refresh (7d) |
| POST | `/api/v1/auth/refresh` | Rotaciona o par de tokens a partir do refresh token |
| POST/GET | `/api/v1/users/` · GET/PUT/DELETE `/api/v1/users/{id}` | CRUD (PUT/DELETE só o próprio usuário; senha PBKDF2, nunca exposta) |
| GET | `/api/v1/users/me` | Usuário autenticado pelo JWT |
| POST/GET/DELETE | `/api/v1/subscriptions/` | Inscrições por tópico (`NEO`, `APOD`, ...) — escrita só para si mesmo, com JWT |
| GET | `/api/v1/events/` | Eventos persistidos pelos workers |
| GET | `/api/v1/events/nasa/apod?date=YYYY-MM-DD` | APOD via proxy com cache Redis (1h) |
| GET | `/api/v1/events/nasa/neo` | Asteroides próximos de hoje (NeoWs, cache 1h) |
| POST 🔒👑 | `/api/v1/events/trigger-ingestion` | **202, só admin** — `source`: `NEO` \| `APOD` \| `ALL`; quem busca/persiste é a Lambda |
| GET | `/api/v1/alerts/logs` | Auditoria dos alertas enviados (`notification_logs`) |

## Estrutura

```
astro-event-pipeline/
├── api/                      # Serviço FastAPI
│   ├── app/
│   │   ├── core/             # config, database, security, rate-limit
│   │   ├── models/           # users, subscriptions, astronomical_events, notification_logs
│   │   ├── schemas/          # Pydantic
│   │   ├── routers/          # health, users, subscriptions, events, alerts
│   │   └── services/         # NASA (cache), Redis, produtor SQS
│   ├── migrations/           # Alembic
│   ├── Dockerfile
│   └── requirements.txt
├── workers/                  # Lambdas (ingestão + notificação) + código compartilhado
│   ├── ingestion_lambda/     # SQS/EventBridge -> NASA (NeoWs+APOD) -> Postgres + SQS
│   ├── notification_lambda/  # SQS -> Postgres (assinantes) -> SNS
│   ├── shared/               # config por env vars
│   └── trigger_worker.py     # simulador local dos triggers
├── infra/
│   ├── docker-compose.yml    # Postgres, Redis, LocalStack, API
│   ├── setup_aws.py/.sh      # cria filas (+DLQ), tópico SNS e assinatura — idempotente
├── tests/                    # pytest (API com SQLite + workers com mocks)
├── docs/architecture.md      # diagrama + decisões
├── Makefile                  # make up/down/logs/init-aws/test/lint/trigger
└── README.md
```

## Comandos úteis

```bash
make up          # sobe tudo
make down        # derruba (mantém volumes)
make logs        # logs dos serviços
make init-aws    # provisiona SQS/SNS no LocalStack
make package-lambdas / deploy-lambdas  # zipa e deploya as Lambdas (+gatilhos SQS)
make schedule-ingestion  # EventBridge: ingestão agendada (SCHEDULE_EXPRESSION/SOURCE no .env)
make test        # pytest
make lint        # ruff
make trigger     # dispara a ingestão assíncrona
```

## Testes

```bash
python -m venv .venv && pip install -r api/requirements.txt pytest httpx
python -m pytest -q
```

Os testes usam SQLite em memória, um produtor SQS falso e handlers das Lambdas
com funções injetáveis — nenhuma rede, nenhum LocalStack necessário.

## Roadmap

- [x] **Semana 1** — Fundação: estrutura do monorepo, Docker (Postgres/Redis), models
  (`users`, `subscriptions`, `astronomical_events`, `notification_logs`), CRUD FastAPI, Alembic
- [x] **Semana 2** — NASA (APOD/NeoWs) com cache Redis (TTL 1h), rate-limiter por IP,
  `Dockerfile` da API e `docker compose` subindo tudo com um comando
- [x] **Semana 3** — LocalStack no compose, `setup_aws` criando SQS (+DLQ)/SNS/assinatura,
  Lambda de ingestão e de notificação (+ simulador local `trigger_worker.py`)
- [x] **Semana 4** — Testes pytest ponta a ponta (API + workers), DLQs, `Makefile`, README/diagrama, Ruff
- [x] Persistência pelos workers: ingestão faz upsert em `astronomical_events`
  (idempotente por `external_id`) e a notificação grava `notification_logs` com `event_id`;
  falha de banco degrada sem travar o pipeline
- [x] Autenticação JWT (login OAuth2, `SECRET_KEY`, endpoints de escrita protegidos,
  ownership nas inscrições/conta) e e-mail via SES quando `EMAIL_FROM` está configurado
- [x] Empacotamento/deploy das Lambdas: `make package-lambdas` (wheel manylinux cp311,
  senão o zip quebra no Linux) + `make deploy-lambdas` (boto3, idempotente, gatilhos SQS)
- [x] Refresh token (rotação, claim `type` separado do access) e roles no JWT
  (`user`/`admin` lidos do banco; trigger manual é admin-only)
- [x] Disparo agendado via EventBridge (`make schedule-ingestion`, cron diário, `source=ALL`)
- [x] Tópico APOD na ingestão (fetch, upsert `APOD-<data>`, notificação com a explicação)
- [ ] Envio por SMS (SNS) e interface web mínima

## Decisões de arquitetura

- A API nunca busca a NASA no fluxo de alerta: ela só enfileira e responde `202`.
  Busca síncrona (com cache) existe apenas nos GETs de leitura rápida.
- Lambdas escritas como funções puras com dependências injetáveis — testáveis sem
  AWS e executáveis tanto no LocalStack (simulador) quanto na AWS real via zip.
- Redis é fail-open: se cair, cache/rate-limit degradam, a API continua.
- `create_all` no startup é conveniência de dev; em produção use
  `alembic upgrade head` com `DATABASE_URL` apontando para o Postgres.
