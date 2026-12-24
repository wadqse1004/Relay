from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.socketio_server import emit_chat_message_after_commit
from app.models.message import Message
from app.repositories import channel_repository, message_repository
from app.schemas.message import MessageCreate


MAX_MESSAGE_LENGTH = 4000


def _serialize_message_row(row) -> dict:
    message, sender_name, sender_employee_no, message_type = row
    return {
        "id": message.id,
        "channel_id": message.channel_id,
        "sender_id": message.sender_id,
        "sender_name": sender_name,
        "sender_employee_no": sender_employee_no,
        "message_type": message_type,
        "content": message.content,
        "parent_message_id": message.parent_message_id,
        "is_edited": message.is_edited,
        "edited_at": message.edited_at,
        "is_deleted": message.is_deleted,
        "deleted_at": message.deleted_at,
        "created_at": message.created_at,
        "updated_at": message.updated_at,
    }


def build_message_event_payload(serialized: dict) -> dict:
    return {
        "id": serialized["id"],
        "channel_id": serialized["channel_id"],
        "sender_id": serialized["sender_id"],
        "sender_name": serialized["sender_name"],
        "sender_employee_no": serialized["sender_employee_no"],
        "message_type": serialized["message_type"],
        "content": serialized["content"],
        "parent_message_id": serialized["parent_message_id"],
        "is_edited": serialized["is_edited"],
        "edited_at": (
            serialized["edited_at"].isoformat()
            if serialized["edited_at"] is not None
            else None
        ),
        "is_deleted": serialized["is_deleted"],
        "deleted_at": (
            serialized["deleted_at"].isoformat()
            if serialized["deleted_at"] is not None
            else None
        ),
        "created_at": serialized["created_at"].isoformat(),
        "updated_at": serialized["updated_at"].isoformat(),
    }


def _assert_active_channel_member(
    db: Session,
    channel_id: int,
    user_id: int,
):
    channel_row = channel_repository.find_active_channel_with_type(
        db, channel_id
    )
    if channel_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="채널을 찾을 수 없습니다.",
        )

    channel, ch_type, _ = channel_row
    membership = channel_repository.find_active_member_with_role(
        db, channel_id, user_id
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="채널에 참여한 멤버만 메시지에 접근할 수 있습니다.",
        )

    return channel, ch_type, membership


def create_message(
    db: Session,
    channel_id: int,
    sender_id: int,
    request: MessageCreate,
) -> dict:
    """
    메시지 작성 vs 멤버 강퇴/탈퇴/채널 보관 동시성 제어:
      - channels (FOR SHARE) -> channel_members (FOR SHARE) 순서로 락 획득
      - 일반 메시지 동시 작성 간에는 서로 블로킹하지 않으며(FOR SHARE 호환),
        멤버 강퇴/탈퇴(FOR UPDATE)와는 직렬화되어 강퇴 직후 무단 작성 방지
    """
    try:
        channel = channel_repository.find_active_channel_for_share(
            db=db,
            channel_id=channel_id,
        )
        if channel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="채널을 찾을 수 없습니다.",
            )

        member = channel_repository.find_active_member_for_share(
            db=db,
            channel_id=channel_id,
            user_id=sender_id,
        )
        if member is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="채널에 참여한 멤버만 메시지를 작성할 수 있습니다.",
            )

        if channel.is_archived:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="보관된 채널에는 메시지를 작성할 수 없습니다.",
            )

        trimmed = request.content.strip()
        if not trimmed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="메시지 내용을 입력해주세요.",
            )

        if len(trimmed) > MAX_MESSAGE_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"메시지는 최대 {MAX_MESSAGE_LENGTH}자까지 입력할 수 있습니다.",
            )

        if request.parent_message_id is not None:
            parent_msg = message_repository.find_active_message_in_channel(
                db=db,
                channel_id=channel_id,
                message_id=request.parent_message_id,
            )
            if parent_msg is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="동일 채널에 존재하는 메시지만 상위 메시지로 참조할 수 있습니다.",
                )

        text_type = channel_repository.find_common_code(
            db, "MESSAGE_TYPE", "TEXT"
        )
        if text_type is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="메시지 유형 공통코드(TEXT)를 찾을 수 없습니다.",
            )

        now = datetime.now()
        message = Message(
            channel_id=channel_id,
            sender_id=sender_id,
            message_type_id=text_type.id,
            content=trimmed,
            parent_message_id=request.parent_message_id,
            is_edited=False,
            edited_at=None,
            is_deleted=False,
            deleted_at=None,
            is_active=True,
            created_by=sender_id,
            created_at=now,
            updated_by=sender_id,
            updated_at=now,
        )
        message_repository.add_message(db, message)
        db.commit()

        row = message_repository.find_message_row_by_id(db, message.id)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="생성된 메시지를 조회할 수 없습니다.",
            )

        response_data = _serialize_message_row(row)
        event_payload = build_message_event_payload(response_data)

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("CREATE MESSAGE ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="메시지 등록 처리 중 오류가 발생했습니다.",
        )

    # DB Transaction commit 완료 이후 best-effort 실시간 전송 (실패해도 rollback 금지)
    emit_chat_message_after_commit(channel_id, event_payload)
    return response_data


def get_messages(
    db: Session,
    channel_id: int,
    viewer_id: int,
    limit: int = 30,
    before_id: int | None = None,
    after_id: int | None = None,
) -> dict:
    _assert_active_channel_member(
        db=db,
        channel_id=channel_id,
        user_id=viewer_id,
    )

    if before_id is not None and after_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="before_id와 after_id는 동시에 지정할 수 없습니다.",
        )

    safe_limit = max(1, min(limit, 100))

    if after_id is not None:
        cursor_msg = message_repository.find_active_message_in_channel(
            db=db,
            channel_id=channel_id,
            message_id=after_id,
        )
        if cursor_msg is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재 채널에 존재하지 않는 커서 메시지입니다.",
            )

        rows = message_repository.find_channel_messages_after(
            db=db,
            channel_id=channel_id,
            limit=safe_limit,
            cursor_created_at=cursor_msg.created_at,
            cursor_id=cursor_msg.id,
        )
        has_more = len(rows) > safe_limit
        page_rows = rows[:safe_limit]
        next_cursor = page_rows[-1][0].id if has_more and page_rows else None

        return {
            "items": [_serialize_message_row(row) for row in page_rows],
            "next_cursor": next_cursor,
            "has_more": has_more,
        }

    cursor_created_at = None
    cursor_id = None
    if before_id is not None:
        cursor_msg = message_repository.find_active_message_in_channel(
            db=db,
            channel_id=channel_id,
            message_id=before_id,
        )
        if cursor_msg is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재 채널에 존재하지 않는 커서 메시지입니다.",
            )
        cursor_created_at = cursor_msg.created_at
        cursor_id = cursor_msg.id

    rows_desc = message_repository.find_channel_messages_before(
        db=db,
        channel_id=channel_id,
        limit=safe_limit,
        cursor_created_at=cursor_created_at,
        cursor_id=cursor_id,
    )
    has_more = len(rows_desc) > safe_limit
    page_rows_desc = rows_desc[:safe_limit]

    # 가장 오래된 메시지 ID를 다음 이전 페이지 커서로 반환
    next_cursor = (
        page_rows_desc[-1][0].id if has_more and page_rows_desc else None
    )

    # 채팅 화면 표시 순서(오래된 순 -> 최신 순)로 정렬하여 반환
    page_rows_asc = list(reversed(page_rows_desc))

    return {
        "items": [_serialize_message_row(row) for row in page_rows_asc],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }
