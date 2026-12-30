from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.socketio_server import (
    emit_chat_message_after_commit,
    emit_chat_message_deleted_after_commit,
    emit_chat_message_updated_after_commit,
    emit_chat_reaction_updated_after_commit,
    emit_chat_thread_reply_after_commit,
    emit_notifications_after_commit,
)
from app.models.message import Message
from app.repositories import channel_repository, message_repository
from app.schemas.message import (
    MessageCreate,
    MessageReactionRequest,
    MessageUpdate,
    ThreadReplyCreate,
)
from app.services import mention_service, notification_service


MAX_MESSAGE_LENGTH = 4000
MAX_EMOJI_LENGTH = 50
MAX_SYNC_MESSAGE_IDS = 200


def _validate_message_content(raw_content: str) -> str:
    trimmed = raw_content.strip()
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
    return trimmed


def _validate_emoji(raw_emoji: str) -> str:
    trimmed = raw_emoji.strip()
    if not trimmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="리액션 이모지를 입력해주세요.",
        )
    if len(trimmed) > MAX_EMOJI_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"리액션 이모지는 최대 {MAX_EMOJI_LENGTH}자까지 입력할 수 있습니다.",
        )
    if any(ch.isspace() or ord(ch) < 32 for ch in trimmed):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="유효하지 않은 리액션 이모지 형식입니다.",
        )
    return trimmed


def _serialize_message_row(
    row,
    reply_count: int = 0,
    reactions: list[dict] | None = None,
    parent_reply_count: int | None = None,
    mentioned_user_ids: list[int] | None = None,
) -> dict:
    message, sender_name, sender_employee_no, message_type = row
    is_deleted = bool(message.is_deleted)
    return {
        "id": message.id,
        "channel_id": message.channel_id,
        "sender_id": message.sender_id,
        "sender_name": sender_name,
        "sender_employee_no": sender_employee_no,
        "message_type": message_type,
        # Soft Delete된 메시지의 원본 본문은 REST/Socket/스레드 미리보기 어디에도 노출하지 않는다.
        "content": "" if is_deleted else message.content,
        "parent_message_id": message.parent_message_id,
        "is_edited": False if is_deleted else message.is_edited,
        "edited_at": None if is_deleted else message.edited_at,
        "is_deleted": is_deleted,
        "deleted_at": message.deleted_at,
        "created_at": message.created_at,
        "updated_at": message.updated_at,
        "reply_count": reply_count if message.parent_message_id is None else 0,
        "parent_reply_count": parent_reply_count,
        "mentioned_user_ids": mentioned_user_ids or [],
        "reactions": [] if is_deleted else (reactions or []),
    }


def _serialize_message_rows_batch(
    db: Session,
    rows: list,
    viewer_id: int | None,
) -> list[dict]:
    if not rows:
        return []

    message_ids = [int(row[0].id) for row in rows]
    top_level_ids = [
        int(row[0].id) for row in rows if row[0].parent_message_id is None
    ]
    non_deleted_ids = [
        int(row[0].id) for row in rows if not row[0].is_deleted
    ]

    reply_counts = message_repository.count_active_replies_by_parent_ids(
        db, top_level_ids
    )
    reactions_map = message_repository.find_reaction_summaries_by_message_ids(
        db, non_deleted_ids, viewer_id=viewer_id
    )

    serialized = []
    for row in rows:
        mid = int(row[0].id)
        serialized.append(
            _serialize_message_row(
                row,
                reply_count=reply_counts.get(mid, 0),
                reactions=reactions_map.get(mid, []),
            )
        )
    return serialized


def build_message_event_payload(serialized: dict) -> dict:
    """
    공용 channel:{channel_id} Room 전송용 사용자 중립 메시지 payload.
    특정 사용자의 reacted_by_me 값을 포함하지 않으며, 삭제 메시지 본문을 노출하지 않는다.
    """
    is_deleted = bool(serialized["is_deleted"])
    return {
        "id": serialized["id"],
        "channel_id": serialized["channel_id"],
        "sender_id": serialized["sender_id"],
        "sender_name": serialized["sender_name"],
        "sender_employee_no": serialized["sender_employee_no"],
        "message_type": serialized["message_type"],
        "content": "" if is_deleted else serialized["content"],
        "parent_message_id": serialized["parent_message_id"],
        "is_edited": False if is_deleted else serialized["is_edited"],
        "edited_at": (
            serialized["edited_at"].isoformat()
            if (not is_deleted and serialized["edited_at"] is not None)
            else None
        ),
        "is_deleted": is_deleted,
        "deleted_at": (
            serialized["deleted_at"].isoformat()
            if serialized["deleted_at"] is not None
            else None
        ),
        "created_at": serialized["created_at"].isoformat(),
        "updated_at": serialized["updated_at"].isoformat(),
        "reply_count": serialized.get("reply_count", 0),
        "reactions": [],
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


def _lock_channel_and_member_for_write(
    db: Session,
    channel_id: int,
    actor_id: int,
):
    """
    일관된 Lock 순서: channels (FOR SHARE) -> channel_members (FOR SHARE)
    보관 채널 및 비멤버 변경 요청을 공통 차단한다.
    """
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
        user_id=actor_id,
    )
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="채널에 참여한 멤버만 메시지를 작성·변경할 수 있습니다.",
        )

    if channel.is_archived:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="보관된 채널에서는 메시지를 작성·변경할 수 없습니다.",
        )

    return channel, member


def create_message(
    db: Session,
    channel_id: int,
    sender_id: int,
    request: MessageCreate,
) -> dict:
    """
    메시지/스레드 답글 작성 동시성 제어:
      - channels (FOR SHARE) -> channel_members (FOR SHARE) [-> parent message (FOR SHARE)]
      - 일반 최상위 메시지: commit 후 chat:message:new + chat:unread:updated emit
      - 스레드 답글: commit 후 chat:thread:reply:new emit (일반 채널 미읽음 제외)
    """
    is_thread_reply = request.parent_message_id is not None
    parent_reply_count: int | None = None
    mentioned_user_ids: list[int] = []
    notification_payloads: list[dict] = []

    try:
        channel, member = _lock_channel_and_member_for_write(
            db, channel_id, sender_id
        )
        trimmed = _validate_message_content(request.content)

        if request.parent_message_id is not None:
            parent_msg = message_repository.find_active_message_in_channel_for_share(
                db=db,
                channel_id=channel_id,
                message_id=request.parent_message_id,
            )
            if parent_msg is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="동일 채널에 존재하는 메시지만 상위 메시지로 참조할 수 있습니다.",
                )
            if parent_msg.parent_message_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="스레드 답글에는 중첩 답글을 작성할 수 없습니다.",
                )
            if parent_msg.is_deleted:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="삭제된 메시지에는 새 답글을 작성할 수 없습니다.",
                )

        if request.mentions:
            author_role_obj = channel_repository.find_common_code_by_id(
                db, member.role_id
            )
            author_role = (
                author_role_obj.code if author_role_obj is not None else "MEMBER"
            )
            mentioned_user_ids = mention_service.resolve_chat_mention_recipients(
                db=db,
                channel_id=channel_id,
                author_id=sender_id,
                author_role=author_role,
                mentions=request.mentions,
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

        created_notifications = []
        if mentioned_user_ids:
            author_user = channel_repository.find_active_user_by_id(
                db, sender_id
            )
            if author_user is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="유효하지 않은 작성자입니다.",
                )
            created_notifications = (
                notification_service.create_chat_mention_notifications(
                    db=db,
                    channel=channel,
                    message=message,
                    author=author_user,
                    recipient_ids=mentioned_user_ids,
                    created_at=now,
                )
            )

        db.commit()

        row = message_repository.find_message_row_by_id(db, message.id)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="생성된 메시지를 조회할 수 없습니다.",
            )

        if is_thread_reply and request.parent_message_id is not None:
            parent_reply_count = message_repository.count_active_replies_for_parent(
                db, request.parent_message_id
            )

        response_data = _serialize_message_row(
            row,
            reply_count=0,
            reactions=[],
            parent_reply_count=parent_reply_count,
            mentioned_user_ids=mentioned_user_ids,
        )
        event_payload = build_message_event_payload(response_data)

        if created_notifications:
            notification_payloads = [
                notification_service.build_notification_event_payload(
                    notification=notif,
                    notification_type=type_code,
                    notification_type_name=type_name,
                    channel_id=channel_id,
                    parent_message_id=message.parent_message_id,
                )
                for notif, type_code, type_name in created_notifications
            ]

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

    # DB Transaction commit 완료 이후 best-effort 실시간 전송
    if is_thread_reply and request.parent_message_id is not None:
        emit_chat_thread_reply_after_commit(
            channel_id,
            {
                "channel_id": channel_id,
                "parent_message_id": request.parent_message_id,
                "reply_count": parent_reply_count or 0,
                "reply": event_payload,
            },
        )
    else:
        emit_chat_message_after_commit(channel_id, event_payload)

    if notification_payloads:
        emit_notifications_after_commit(notification_payloads)

    return response_data


def create_thread_reply(
    db: Session,
    channel_id: int,
    parent_message_id: int,
    sender_id: int,
    request: ThreadReplyCreate,
) -> dict:
    return create_message(
        db=db,
        channel_id=channel_id,
        sender_id=sender_id,
        request=MessageCreate(
            content=request.content,
            parent_message_id=parent_message_id,
            mentions=request.mentions,
        ),
    )


def update_message(
    db: Session,
    channel_id: int,
    message_id: int,
    actor_id: int,
    request: MessageUpdate,
) -> dict:
    """
    메시지 수정 (최상위 메시지 및 스레드 답글 공통):
      - Lock 순서: channels (FOR SHARE) -> channel_members (FOR SHARE) -> messages (FOR UPDATE)
      - 작성자 본인만 허용, 삭제/보관 차단, 동일 본문 멱등성 보장(이벤트 미발생)
    """
    changed = False
    event_payload: dict | None = None

    try:
        _lock_channel_and_member_for_write(db, channel_id, actor_id)
        trimmed = _validate_message_content(request.content)

        message = message_repository.find_active_message_in_channel_for_update(
            db=db,
            channel_id=channel_id,
            message_id=message_id,
        )
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="메시지를 찾을 수 없습니다.",
            )

        if message.sender_id != actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="본인이 작성한 메시지만 수정할 수 있습니다.",
            )

        if message.is_deleted:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="삭제된 메시지는 수정할 수 없습니다.",
            )

        if message.content != trimmed:
            now = datetime.now()
            message.content = trimmed
            message.is_edited = True
            message.edited_at = now
            message.updated_by = actor_id
            message.updated_at = now
            db.flush()
            changed = True

        db.commit()

        row = message_repository.find_message_row_by_id(db, message.id)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="수정된 메시지를 조회할 수 없습니다.",
            )

        response_data = _serialize_message_rows_batch(db, [row], viewer_id=actor_id)[0]
        if changed:
            event_payload = {
                "id": response_data["id"],
                "channel_id": response_data["channel_id"],
                "parent_message_id": response_data["parent_message_id"],
                "content": response_data["content"],
                "is_edited": response_data["is_edited"],
                "edited_at": (
                    response_data["edited_at"].isoformat()
                    if response_data["edited_at"] is not None
                    else None
                ),
                "updated_at": response_data["updated_at"].isoformat(),
            }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("UPDATE MESSAGE ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="메시지 수정 처리 중 오류가 발생했습니다.",
        )

    if changed and event_payload is not None:
        emit_chat_message_updated_after_commit(channel_id, event_payload)

    return response_data


def delete_message(
    db: Session,
    channel_id: int,
    message_id: int,
    actor_id: int,
) -> dict:
    """
    메시지 Soft Delete (최상위 메시지 및 스레드 답글 공통):
      - Lock 순서: channels (FOR SHARE) -> channel_members (FOR SHARE) -> messages (FOR UPDATE)
      - 작성자 본인만 허용, 보관 채널 차단, 반복 삭제 멱등성 보장
      - 원본 본문은 REST/Socket/스레드 미리보기 어디에도 노출하지 않음
    """
    changed = False
    is_top_level = True
    event_payload: dict | None = None

    try:
        _lock_channel_and_member_for_write(db, channel_id, actor_id)

        message = message_repository.find_active_message_in_channel_for_update(
            db=db,
            channel_id=channel_id,
            message_id=message_id,
        )
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="메시지를 찾을 수 없습니다.",
            )

        if message.sender_id != actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="본인이 작성한 메시지만 삭제할 수 있습니다.",
            )

        is_top_level = message.parent_message_id is None
        parent_message_id = message.parent_message_id

        if not message.is_deleted:
            now = datetime.now()
            message.is_deleted = True
            message.deleted_at = now
            message.updated_by = actor_id
            message.updated_at = now
            db.flush()
            changed = True

        db.commit()

        row = message_repository.find_message_row_by_id(db, message.id)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="삭제된 메시지를 조회할 수 없습니다.",
            )

        response_data = _serialize_message_rows_batch(db, [row], viewer_id=actor_id)[0]
        parent_reply_count = (
            message_repository.count_active_replies_for_parent(
                db, parent_message_id
            )
            if parent_message_id is not None
            else None
        )
        response_data["parent_reply_count"] = parent_reply_count
        if changed:
            event_payload = {
                "id": response_data["id"],
                "channel_id": response_data["channel_id"],
                "parent_message_id": parent_message_id,
                "is_deleted": True,
                "deleted_at": (
                    response_data["deleted_at"].isoformat()
                    if response_data["deleted_at"] is not None
                    else None
                ),
                "updated_at": response_data["updated_at"].isoformat(),
                "parent_reply_count": parent_reply_count,
            }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("DELETE MESSAGE ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="메시지 삭제 처리 중 오류가 발생했습니다.",
        )

    if changed and event_payload is not None:
        emit_chat_message_deleted_after_commit(
            channel_id,
            event_payload,
            is_top_level=is_top_level,
        )

    return response_data


def get_messages(
    db: Session,
    channel_id: int,
    viewer_id: int,
    limit: int = 30,
    before_id: int | None = None,
    after_id: int | None = None,
    sync_ids: list[int] | None = None,
) -> dict:
    _assert_active_channel_member(
        db=db,
        channel_id=channel_id,
        user_id=viewer_id,
    )

    if sync_ids is not None:
        if before_id is not None or after_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ids 동기화 조회는 before_id/after_id와 함께 사용할 수 없습니다.",
            )
        deduped_ids = list(dict.fromkeys(sync_ids))[:MAX_SYNC_MESSAGE_IDS]
        rows = message_repository.find_channel_messages_by_ids(
            db=db,
            channel_id=channel_id,
            message_ids=deduped_ids,
        )
        return {
            "items": _serialize_message_rows_batch(db, rows, viewer_id=viewer_id),
            "next_cursor": None,
            "has_more": False,
        }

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
        if cursor_msg is None or cursor_msg.parent_message_id is not None:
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
            "items": _serialize_message_rows_batch(
                db, page_rows, viewer_id=viewer_id
            ),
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
        if cursor_msg is None or cursor_msg.parent_message_id is not None:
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

    next_cursor = (
        page_rows_desc[-1][0].id if has_more and page_rows_desc else None
    )
    page_rows_asc = list(reversed(page_rows_desc))

    return {
        "items": _serialize_message_rows_batch(
            db, page_rows_asc, viewer_id=viewer_id
        ),
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def get_thread_replies(
    db: Session,
    channel_id: int,
    parent_message_id: int,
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

    parent_msg = message_repository.find_active_message_in_channel(
        db=db,
        channel_id=channel_id,
        message_id=parent_message_id,
    )
    if parent_msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="상위 메시지를 찾을 수 없습니다.",
        )
    if parent_msg.parent_message_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="스레드 답글에는 하위 스레드가 존재하지 않습니다.",
        )

    parent_row = message_repository.find_message_row_by_id(db, parent_msg.id)
    if parent_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="상위 메시지를 찾을 수 없습니다.",
        )

    safe_limit = max(1, min(limit, 100))

    if after_id is not None:
        cursor_msg = message_repository.find_active_message_in_channel(
            db=db,
            channel_id=channel_id,
            message_id=after_id,
        )
        if cursor_msg is None or cursor_msg.parent_message_id != parent_message_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재 스레드에 존재하지 않는 커서 답글입니다.",
            )

        rows = message_repository.find_thread_replies_after(
            db=db,
            channel_id=channel_id,
            parent_message_id=parent_message_id,
            limit=safe_limit,
            cursor_created_at=cursor_msg.created_at,
            cursor_id=cursor_msg.id,
        )
        has_more = len(rows) > safe_limit
        page_rows = rows[:safe_limit]
        next_cursor = page_rows[-1][0].id if has_more and page_rows else None
        serialized_all = _serialize_message_rows_batch(
            db, [parent_row, *page_rows], viewer_id=viewer_id
        )
        return {
            "parent_message": serialized_all[0],
            "items": serialized_all[1:],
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
        if cursor_msg is None or cursor_msg.parent_message_id != parent_message_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재 스레드에 존재하지 않는 커서 답글입니다.",
            )
        cursor_created_at = cursor_msg.created_at
        cursor_id = cursor_msg.id

    rows_desc = message_repository.find_thread_replies_before(
        db=db,
        channel_id=channel_id,
        parent_message_id=parent_message_id,
        limit=safe_limit,
        cursor_created_at=cursor_created_at,
        cursor_id=cursor_id,
    )
    has_more = len(rows_desc) > safe_limit
    page_rows_desc = rows_desc[:safe_limit]
    next_cursor = (
        page_rows_desc[-1][0].id if has_more and page_rows_desc else None
    )
    page_rows_asc = list(reversed(page_rows_desc))

    serialized_all = _serialize_message_rows_batch(
        db, [parent_row, *page_rows_asc], viewer_id=viewer_id
    )
    return {
        "parent_message": serialized_all[0],
        "items": serialized_all[1:],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def _mutate_reaction(
    db: Session,
    channel_id: int,
    message_id: int,
    actor_id: int,
    raw_emoji: str,
    add: bool,
) -> dict:
    """
    이모지 리액션 추가(PUT) / 제거(DELETE) 멱등 처리:
      - Lock 순서: channels (FOR SHARE) -> channel_members (FOR SHARE) -> messages (FOR SHARE)
        -> message_reactions (FOR UPDATE / ON CONFLICT)
      - messages (FOR SHARE)로 delete_message의 FOR UPDATE와 직렬화하여 삭제·리액션 경합 방어
      - 공용 Room에는 reacted_by_me를 제외하고 사용자 중립 집계(emoji, count)만 emit
    """
    changed = False
    event_payload: dict | None = None

    try:
        _lock_channel_and_member_for_write(db, channel_id, actor_id)
        emoji = _validate_emoji(raw_emoji)

        message = message_repository.find_active_message_in_channel_for_share(
            db=db,
            channel_id=channel_id,
            message_id=message_id,
        )
        if message is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="메시지를 찾을 수 없습니다.",
            )

        if message.is_deleted:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="삭제된 메시지에는 리액션을 변경할 수 없습니다.",
            )

        now = datetime.now()
        if add:
            changed = message_repository.upsert_active_reaction(
                db=db,
                message_id=message_id,
                user_id=actor_id,
                emoji=emoji,
                now=now,
            )
        else:
            changed = message_repository.deactivate_reaction(
                db=db,
                message_id=message_id,
                user_id=actor_id,
                emoji=emoji,
                now=now,
            )

        db.commit()

        viewer_reactions = message_repository.find_reaction_summaries_by_message_ids(
            db, [message_id], viewer_id=actor_id
        ).get(message_id, [])

        response_data = {
            "channel_id": channel_id,
            "message_id": message_id,
            "parent_message_id": message.parent_message_id,
            "emoji": emoji,
            "reacted_by_me": any(
                r["emoji"] == emoji and r["reacted_by_me"]
                for r in viewer_reactions
            ),
            "reactions": viewer_reactions,
        }

        if changed:
            neutral_reactions = [
                {"emoji": r["emoji"], "count": r["count"]}
                for r in viewer_reactions
            ]
            event_payload = {
                "channel_id": channel_id,
                "message_id": message_id,
                "parent_message_id": message.parent_message_id,
                "actor_id": actor_id,
                "emoji": emoji,
                "action": "ADDED" if add else "REMOVED",
                "reactions": neutral_reactions,
                "updated_at": now.isoformat(),
            }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("MUTATE REACTION ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="리액션 처리 중 오류가 발생했습니다.",
        )

    if changed and event_payload is not None:
        emit_chat_reaction_updated_after_commit(channel_id, event_payload)

    return response_data


def add_reaction(
    db: Session,
    channel_id: int,
    message_id: int,
    actor_id: int,
    request: MessageReactionRequest,
) -> dict:
    return _mutate_reaction(
        db=db,
        channel_id=channel_id,
        message_id=message_id,
        actor_id=actor_id,
        raw_emoji=request.emoji,
        add=True,
    )


def remove_reaction(
    db: Session,
    channel_id: int,
    message_id: int,
    actor_id: int,
    raw_emoji: str,
) -> dict:
    return _mutate_reaction(
        db=db,
        channel_id=channel_id,
        message_id=message_id,
        actor_id=actor_id,
        raw_emoji=raw_emoji,
        add=False,
    )
