from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.notification import (
    NotificationReadAllResponse,
    NotificationReadResponse,
    NotificationResponse,
    NotificationUnreadCountResponse,
)
from app.services import notification_service


router = APIRouter(
    prefix="/api/notifications",
    tags=["Notifications"],
)


def _assert_self_recipient(
    recipient_id: int | None,
    current_user: User,
    detail: str,
) -> None:
    if recipient_id is not None and recipient_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )


@router.get("", response_model=list[NotificationResponse])
def get_notifications(
    recipient_id: int | None = None,
    unread_only: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _assert_self_recipient(
        recipient_id,
        current_user,
        "본인의 알림만 조회할 수 있습니다.",
    )

    return notification_service.get_notifications(
        db=db,
        recipient_id=current_user.id,
        unread_only=unread_only,
        limit=limit,
    )


@router.get("/unread-count", response_model=NotificationUnreadCountResponse)
def get_unread_notification_count(
    recipient_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _assert_self_recipient(
        recipient_id,
        current_user,
        "본인의 미읽음 알림 건수만 조회할 수 있습니다.",
    )

    return notification_service.get_unread_notification_count(
        db=db,
        recipient_id=current_user.id,
    )


@router.patch("/read-all", response_model=NotificationReadAllResponse)
def mark_all_notifications_read(
    recipient_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _assert_self_recipient(
        recipient_id,
        current_user,
        "본인의 알림만 전체 읽음 처리할 수 있습니다.",
    )

    return notification_service.mark_all_notifications_read(
        db=db,
        recipient_id=current_user.id,
    )


@router.patch("/{notification_id}/read", response_model=NotificationReadResponse)
def mark_notification_read(
    notification_id: int,
    recipient_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _assert_self_recipient(
        recipient_id,
        current_user,
        "본인의 알림만 읽음 처리할 수 있습니다.",
    )

    return notification_service.mark_notification_read(
        db=db,
        notification_id=notification_id,
        recipient_id=current_user.id,
    )
