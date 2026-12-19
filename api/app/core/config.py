from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "astro-event-pipeline"
    api_v1_prefix: str = "/api/v1"
    version: str = "0.1.0"

    # JWT (troque SECRET_KEY em produção! O default abaixo é só para dev local.)
    secret_key: str = "dev-only-change-me-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7

    # Banco: SQLite por padrão para dev/teste local; compose injeta Postgres.
    database_url: str = "sqlite:///./astro.db"

    # Redis (cache NASA + rate-limit). Se cair, a API degrada sem travar.
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 3600
    rate_limit_per_minute: int = 60

    # NASA Open APIs (pegue uma chave grátis em api.nasa.gov; DEMO_KEY tem limites baixos)
    nasa_api_key: str = "DEMO_KEY"
    nasa_base_url: str = "https://api.nasa.gov"

    # AWS / LocalStack
    aws_endpoint_url: str | None = "http://localhost:4566"
    aws_region: str = "us-east-1"
    aws_access_key_id: str = "test"
    aws_secret_access_key: str = "test"
    sqs_ingestion_queue: str = "astro-ingestion-queue"
    sqs_notification_queue: str = "astro-notification-queue"
    sns_topic_name: str = "astro-events"
    # False em dev local sem LocalStack: o trigger apenas loga a mensagem.
    queue_enabled: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
