import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.subscription import Subscription
from app.models.user import User
from app.schemas.subscription import SubscriptionCreate, SubscriptionOut

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.post("/", response_model=SubscriptionOut, status_code=status.HTTP_201_CREATED)
def create_subscription(
    payload: SubscriptionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Subscription:
    if payload.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Você só pode assinar tópicos para si mesmo.")
    if db.get(User, payload.user_id) is None:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    subscription = Subscription(user_id=payload.user_id, topic=payload.topic)
    db.add(subscription)
    db.commit()
    db.refresh(subscription)
    return subscription


@router.get("/", response_model=list[SubscriptionOut])
def list_subscriptions(
    user_id: uuid.UUID | None = None, db: Session = Depends(get_db)
) -> list[Subscription]:
    stmt = select(Subscription).order_by(Subscription.created_at)
    if user_id is not None:
        stmt = stmt.where(Subscription.user_id == user_id)
    return list(db.scalars(stmt))


@router.delete("/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subscription(
    subscription_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    subscription = db.get(Subscription, subscription_id)
    if subscription is None:
        raise HTTPException(status_code=404, detail="Inscrição não encontrada.")
    if subscription.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Você só pode excluir as próprias inscrições.")
    db.delete(subscription)
    db.commit()
