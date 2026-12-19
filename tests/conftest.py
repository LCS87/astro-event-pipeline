import os
import sys

# API e workers entram no path como pacotes soltos (mesma estrutura do deploy).
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "api"), os.path.join(ROOT, "workers")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["QUEUE_ENABLED"] = "false"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"

import app.models  # noqa: E402,F401
import pytest  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.routers.events import get_queue_service  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402


class FakeQueueService:
    """Substitui o SQS real nos testes — captura a mensagem em vez de enviar."""

    last_payload = None

    @property
    def queue_name(self):
        return "fake-queue"

    def enqueue_trigger(self, action="fetch_nasa_data", source="NEO"):
        type(self).last_payload = {"action": action, "source": source}
        return {
            "queue": self.queue_name,
            "message_id": "fake-message-id",
            "payload": type(self).last_payload,
        }


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_queue_service] = FakeQueueService
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
