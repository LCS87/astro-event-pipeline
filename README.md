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
```

Depois:

```bash
curl localhost:8000/health
# crie um usuário e uma inscrição
curl -X POST localhost:8000/api/v1/users/ -H 'Content-Type: application/json' \
  -d '{"name":"Ada","email":"ada@example.com","password":"segredo123"}'
curl -X POST localhost:8000/api/v1/subscriptions/ -H 'Content-Type: application/json' \
  -d '{"user_id":"<uuid>","topic":"NEO"}'
# dispare a ingestão assíncrona (202 Accepted — a API não consulta a NASA aqui)
curl -X POST localhost:8000/api/v1/events/trigger-ingestion -H 'Content-Type: application/json' \
  -d '{"action":"fetch_nasa_data","source":"NEO"}'
# rode os workers localmente (simulam o trigger das Lambdas)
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
| POST/GET/PUT/DELETE | `/api/v1/users/` | CRUD de usuários (senha com PBKDF2, nunca exposta) |
| POST/GET/DELETE | `/api/v1/subscriptions/` | Inscrições por tópico (`NEO`, `APOD`, `SOLAR_FLARE`, `ECLIPSE`) |
| GET | `/api/v1/events/` | Eventos persistidos pelos workers |
| GET | `/api/v1/events/nasa/apod?date=YYYY-MM-DD` | APOD via proxy com cache Redis (1h) |
| GET | `/api/v1/events/nasa/neo` | Asteroides próximos de hoje (NeoWs, cache 1h) |
| POST | `/api/v1/events/trigger-ingestion` | **202** — enfileira o gatilho na SQS; quem busca na NASA é a Lambda |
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
│   ├── ingestion_lambda/     # SQS -> NASA NeoWs -> SQS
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
- [ ] Persistir eventos da ingestão no Postgres (hoje os workers só enfileiram/publicam)
- [ ] Autenticação JWT real e envio por e-mail (assinatura SNS -> e-mail/SMS)
- [ ] Empacotamento/deploy real das Lambdas via AWS CLI no `Makefile`

## Decisões de arquitetura

- A API nunca busca a NASA no fluxo de alerta: ela só enfileira e responde `202`.
  Busca síncrona (com cache) existe apenas nos GETs de leitura rápida.
- Lambdas escritas como funções puras com dependências injetáveis — testáveis sem
  AWS e executáveis tanto no LocalStack (simulador) quanto na AWS real via zip.
- Redis é fail-open: se cair, cache/rate-limit degradam, a API continua.
- `create_all` no startup é conveniência de dev; em produção use
  `alembic upgrade head` com `DATABASE_URL` apontando para o Postgres.
