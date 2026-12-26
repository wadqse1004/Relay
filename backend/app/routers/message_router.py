from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.message import (
    MessageCreate,
    MessageListResponse,
    MessageReactionMutationResponse,
    MessageReactionRequest,
    MessageResponse,
    MessageUpdate,
    ThreadReplyCreate,
    ThreadReplyListResponse,
)
from app.services import message_service


router = APIRouter(
    prefix="/api/channels",
    tags=["Messages"],
)


def _parse_sync_ids(raw_ids: str | None) -> list[int] | None:
    if raw_ids is None:
        return None
    parts = [part.strip() for part in raw_ids.split(",") if part.strip()]
    if not parts:
        return []
    parsed: list[int] = []
    for part in parts:
        try:
            value = int(part)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ids 파라미터는 양의 정수 목록이어야 합니다.",
            )
        if value <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ids 파라미터는 양의 정수 목록이어야 합니다.",
            )
        parsed.append(value)
    return parsed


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
    ids: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sync_ids = _parse_sync_ids(ids)
    return message_service.get_messages(
        db=db,
        channel_id=channel_id,
        viewer_id=current_user.id,
        limit=limit,
        before_id=before_id,
        after_id=after_id,
        sync_ids=sync_ids,
    )


@router.patch(
    "/{channel_id}/messages/{message_id}",
    response_model=MessageResponse,
)
def update_message(
    channel_id: int,
    message_id: int,
    request: MessageUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return message_service.update_message(
        db=db,
        channel_id=channel_id,
        message_id=message_id,
        actor_id=current_user.id,
        request=request,
    )


@router.delete(
    "/{channel_id}/messages/{message_id}",
    response_model=MessageResponse,
)
def delete_message(
    channel_id: int,
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return message_service.delete_message(
        db=db,
        channel_id=channel_id,
        message_id=message_id,
        actor_id=current_user.id,
    )


@router.get(
    "/{channel_id}/messages/{message_id}/replies",
    response_model=ThreadReplyListResponse,
)
def get_thread_replies(
    channel_id: int,
    message_id: int,
    limit: int = Query(default=30, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    after_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return message_service.get_thread_replies(
        db=db,
        channel_id=channel_id,
        parent_message_id=message_id,
        viewer_id=current_user.id,
        limit=limit,
        before_id=before_id,
        after_id=after_id,
    )


@router.post(
    "/{channel_id}/messages/{message_id}/replies",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_thread_reply(
    channel_id: int,
    message_id: int,
    request: ThreadReplyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if request.sender_id is not None and request.sender_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 답글을 작성할 수 없습니다.",
        )

    return message_service.create_thread_reply(
        db=db,
        channel_id=channel_id,
        parent_message_id=message_id,
        sender_id=current_user.id,
        request=request,
    )


@router.put(
    "/{channel_id}/messages/{message_id}/reactions",
    response_model=MessageReactionMutationResponse,
)
def add_reaction(
    channel_id: int,
    message_id: int,
    request: MessageReactionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return message_service.add_reaction(
        db=db,
        channel_id=channel_id,
        message_id=message_id,
        actor_id=current_user.id,
        request=request,
    )


@router.delete(
    "/{channel_id}/messages/{message_id}/reactions",
    response_model=MessageReactionMutationResponse,
)
def remove_reaction(
    channel_id: int,
    message_id: int,
    request: MessageReactionRequest | None = Body(default=None),
    emoji: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_emoji = (
        request.emoji if request is not None else (emoji or "")
    )
    return message_service.remove_reaction(
        db=db,
        channel_id=channel_id,
        message_id=message_id,
        actor_id=current_user.id,
        raw_emoji=target_emoji,
    )
