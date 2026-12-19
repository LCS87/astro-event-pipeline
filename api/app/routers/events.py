from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_admin_user
from app.models.event import AstronomicalEvent
from app.models.user import User
from app.schemas.event import EventOut, TriggerIngestionRequest, TriggerIngestionResponse
from app.services.nasa import NASAClient, NASAUnavailableError
from app.services.queue import QueueUnavailableError, SQSQueueService

router = APIRouter(prefix="/events", tags=["events"])


def get_nasa_client() -> NASAClient:
    return NASAClient()


def get_queue_service() -> SQSQueueService:
    return SQSQueueService()


@router.get("/", response_model=list[EventOut])
def list_events(db: Session = Depends(get_db)) -> list[AstronomicalEvent]:
    """Eventos já persistidos pelos workers a partir da NASA."""
    return list(db.scalars(select(AstronomicalEvent).order_by(AstronomicalEvent.event_date.desc())))


@router.get("/nasa/apod")
def get_apod(date: str | None = None, nasa: NASAClient = Depends(get_nasa_client)) -> dict:
    """Proxy cacheado (Redis, TTL 1h) da APOD — síncrono, para leitura rápida."""
    try:
        return nasa.get_apod(date)
    except NASAUnavailableError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/nasa/neo")
def get_neo(nasa: NASAClient = Depends(get_nasa_client)) -> dict:
    """Asteroides próximos de hoje (NeoWs), com cache de 1h."""
    try:
        return nasa.get_neo_today()
    except NASAUnavailableError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/trigger-ingestion", response_model=TriggerIngestionResponse, status_code=202)
def trigger_ingestion(
    payload: TriggerIngestionRequest,
    queue: SQSQueueService = Depends(get_queue_service),
    current_user: User = Depends(get_current_admin_user),
) -> TriggerIngestionResponse:
    """Gatilho assíncrono: a API só enfileira na SQS e responde 202 Accepted.

    Quem busca na NASA é a Lambda de ingestão (workers/ingestion_lambda).
    """
    try:
        result = queue.enqueue_trigger(action=payload.action, source=str(payload.source))
    except QueueUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return TriggerIngestionResponse(
        queue=result["queue"],
        message_id=result["message_id"],
        detail="Ingestão enfileirada. Acompanhe pelos logs dos workers.",
        payload=result["payload"],
    )
