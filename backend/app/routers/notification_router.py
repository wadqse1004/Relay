from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.notification import (
    NotificationReadAllResponse,
    NotificationReadResponse,
    NotificationResponse,
)
from app.services import notification_service


router = APIRouter(
    prefix="/api/notifications",
    tags=["Notifications"],
)


@router.get("", response_model=list[NotificationResponse])
def get_notifications(
    # TODO: JWT CurrentUser 연동 전 임시 query parameter
    recipient_id: int,
    unread_only: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return notification_service.get_notifications(
        db=db,
        recipient_id=recipient_id,
        unread_only=unread_only,
        limit=limit,
    )


@router.patch("/read-all", response_model=NotificationReadAllResponse)
def mark_all_notifications_read(
    # TODO: JWT CurrentUser 연동 전 임시 query parameter
    recipient_id: int,
    db: Session = Depends(get_db),
):
    return notification_service.mark_all_notifications_read(
        db=db,
        recipient_id=recipient_id,
    )


@router.patch("/{notification_id}/read", response_model=NotificationReadResponse)
def mark_notification_read(
    notification_id: int,
    # TODO: JWT CurrentUser 연동 전 임시 query parameter
    recipient_id: int,
    db: Session = Depends(get_db),
):
    return notification_service.mark_notification_read(
        db=db,
        notification_id=notification_id,
        recipient_id=recipient_id,
    )
