from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.message import (
    MessageCreate,
    MessageListResponse,
    MessageResponse,
)
from app.services import message_service


router = APIRouter(
    prefix="/api/channels",
    tags=["Messages"],
)


@router.post(
    "/{channel_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_message(
    channel_id: int,
    request: MessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if request.sender_id is not None and request.sender_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 메시지를 작성할 수 없습니다.",
        )

    return message_service.create_message(
        db=db,
        channel_id=channel_id,
        sender_id=current_user.id,
        request=request,
    )


@router.get(
    "/{channel_id}/messages",
    response_model=MessageListResponse,
)
def get_messages(
    channel_id: int,
    limit: int = Query(default=30, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    after_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return message_service.get_messages(
        db=db,
        channel_id=channel_id,
        viewer_id=current_user.id,
        limit=limit,
        before_id=before_id,
        after_id=after_id,
    )
