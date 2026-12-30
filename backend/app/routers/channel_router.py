from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.channel import (
    ChannelCreate,
    ChannelMemberAddRequest,
    ChannelMemberRemoveResponse,
    ChannelMemberResponse,
    ChannelReadUpdateRequest,
    ChannelReadUpdateResponse,
    ChannelResponse,
)
from app.schemas.mention import MentionTargetItem
from app.services import channel_service, mention_service


router = APIRouter(
    prefix="/api/channels",
    tags=["Channels"],
)


@router.post(
    "",
    response_model=ChannelResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_channel(
    request: ChannelCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if request.creator_id is not None and request.creator_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 채널을 생성할 수 없습니다.",
        )

    return channel_service.create_channel(
        db=db,
        creator_id=current_user.id,
        request=request,
    )


@router.get(
    "",
    response_model=list[ChannelResponse],
)
def get_channels(
    channel_type: str | None = None,
    joined_only: bool = False,
    include_archived: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return channel_service.get_channels(
        db=db,
        viewer_id=current_user.id,
        channel_type=channel_type,
        joined_only=joined_only,
        include_archived=include_archived,
    )


@router.get(
    "/{channel_id}",
    response_model=ChannelResponse,
)
def get_channel(
    channel_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return channel_service.get_channel(
        db=db,
        channel_id=channel_id,
        viewer_id=current_user.id,
    )


@router.get(
    "/{channel_id}/members",
    response_model=list[ChannelMemberResponse],
)
def get_channel_members(
    channel_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return channel_service.get_channel_members(
        db=db,
        channel_id=channel_id,
        viewer_id=current_user.id,
    )


@router.post(
    "/{channel_id}/members",
    response_model=ChannelMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_channel_member(
    channel_id: int,
    request: ChannelMemberAddRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return channel_service.add_channel_member(
        db=db,
        channel_id=channel_id,
        actor_id=current_user.id,
        request=request or ChannelMemberAddRequest(),
    )


@router.delete(
    "/{channel_id}/members/{user_id}",
    response_model=ChannelMemberRemoveResponse,
)
def remove_channel_member(
    channel_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return channel_service.remove_channel_member(
        db=db,
        channel_id=channel_id,
        actor_id=current_user.id,
        target_user_id=user_id,
    )


@router.patch(
    "/{channel_id}/read",
    response_model=ChannelReadUpdateResponse,
)
def update_read_position(
    channel_id: int,
    request: ChannelReadUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if request.user_id is not None and request.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인의 읽음 위치를 갱신할 수 없습니다.",
        )

    return channel_service.update_read_position(
        db=db,
        channel_id=channel_id,
        user_id=current_user.id,
        request=request,
    )


@router.get(
    "/{channel_id}/mention-targets",
    response_model=list[MentionTargetItem],
)
def get_channel_mention_targets(
    channel_id: int,
    q: str = "",
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return mention_service.search_channel_mention_targets(
        db=db,
        channel_id=channel_id,
        current_user_id=current_user.id,
        q=q,
        limit=limit,
    )
