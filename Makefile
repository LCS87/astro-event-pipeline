COMPOSE := docker compose -f infra/docker-compose.yml
PY := python3

.PHONY: help up up-build down logs ps init-aws test lint fmt trigger api-dev workers-dev package-lambdas deploy-lambdas schedule-ingestion

help: ## Lista os comandos
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

up: ## Sobe API + Postgres + Redis + LocalStack
	$(COMPOSE) up -d --build

up-build: ## Sobe tudo reconstruindo as imagens
	$(COMPOSE) up -d --build --force-recreate

down: ## Derruba os containers (mantém volumes)
	$(COMPOSE) down

logs: ## Logs de todos os serviços
	$(COMPOSE) logs -f

ps: ## Status dos containers
	$(COMPOSE) ps

init-aws: ## Cria filas SQS (+DLQ), tópico SNS no LocalStack — Windows: usa o .py
	$(PY) infra/setup_aws.py

init-aws-sh: ## Equivalente em Bash (Linux/Git Bash, requer awslocal ou aws cli)
	bash infra/setup_aws.sh

test: ## Roda a suíte pytest
	$(PY) -m pytest -q

lint: ## Ruff
	$(PY) -m ruff check api workers infra tests

fmt: ## Ruff format + auto-fix
	$(PY) -m ruff check --fix api workers infra tests
	$(PY) -m ruff format api workers infra tests

api-dev: ## API local sem Docker (SQLite + sem LocalStack por padrão)
	cd api && QUEUE_ENABLED=false $(PY) -m uvicorn app.main:app --reload --port 8000

package-lambdas: ## Empacota as Lambdas em dist/*.zip
	$(PY) infra/package_lambdas.py

deploy-lambdas: ## Deploy (cria/atualiza) as Lambdas + gatilhos SQS no LocalStack/AWS
	$(PY) infra/deploy_lambdas.py

schedule-ingestion: ## Agenda a ingestão diária no EventBridge (requer deploy-lambdas)
	$(PY) infra/schedule_ingestion.py

trigger: ## Dispara a ingestão assíncrona (202) — requer TOKEN de admin (login em /auth/login)
	curl -s -X POST http://localhost:8000/api/v1/events/trigger-ingestion \
		-H "Content-Type: application/json" \
		-H "Authorization: Bearer $(TOKEN)" \
		-d '{"action": "fetch_nasa_data", "source": "NEO"}'
