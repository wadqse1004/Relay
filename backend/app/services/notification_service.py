from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.channel import Channel
from app.models.issue import Issue
from app.models.message import Message
from app.models.notification import Notification
from app.models.user import User
from app.repositories import notification_repository


def _serialize_notification_row(row) -> dict:
    if len(row) >= 5:
        (
            notification,
            notification_type,
            notification_type_name,
            channel_id,
            parent_message_id,
        ) = row
    else:
        notification, notification_type, notification_type_name = row
        channel_id = None
        parent_message_id = None

    return {
        "id": notification.id,
        "recipient_id": notification.recipient_id,
        "sender_id": notification.sender_id,
        "notification_type": notification_type,
        "notification_type_name": notification_type_name,
        "title": notification.title,
        "message": notification.message,
        "entity_type": notification.entity_type,
        "entity_id": notification.entity_id,
        "channel_id": channel_id,
        "parent_message_id": parent_message_id,
        "is_read": notification.is_read,
        "read_at": notification.read_at,
        "created_at": notification.created_at,
    }


def build_notification_event_payload(
    notification: Notification,
    notification_type: str,
    notification_type_name: str,
    channel_id: int | None = None,
    parent_message_id: int | None = None,
) -> dict:
    return {
        "id": notification.id,
        "recipient_id": notification.recipient_id,
        "sender_id": notification.sender_id,
        "notification_type": notification_type,
        "notification_type_name": notification_type_name,
        "title": notification.title,
        "message": notification.message,
        "entity_type": notification.entity_type,
        "entity_id": notification.entity_id,
        "channel_id": channel_id,
        "parent_message_id": parent_message_id,
        "is_read": notification.is_read,
        "read_at": (
            notification.read_at.isoformat()
            if notification.read_at is not None
            else None
        ),
        "created_at": notification.created_at.isoformat(),
    }


def create_issue_mention_notifications(
    db: Session,
    issue: Issue,
    author: User,
    recipient_ids: list[int],
    created_at: datetime,
) -> list[tuple[Notification, str, str]]:
    """
    호출자(issue_service)의 단일 트랜잭션 내부에서 실행된다.
    commit/rollback은 호출자 Service가 관리한다.
    """
    unique_recipients = sorted(
        {user_id for user_id in recipient_ids if user_id != author.id}
    )

    if not unique_recipients:
        return []

    notification_type = notification_repository.find_common_code(
        db=db,
        group_code="NOTIFICATION_TYPE",
        code="ISSUE_MENTION",
    )

    if notification_type is None:
        raise HTTPException(
            status_code=500,
            detail="알림 유형 공통코드(ISSUE_MENTION)를 찾을 수 없습니다.",
        )

    title = "이슈 댓글에서 멘션되었습니다"
    message = f"{author.name}님이 {issue.issue_no} 댓글에서 회원님을 멘션했습니다."

    created_notifications: list[tuple[Notification, str, str]] = []

    for recipient_id in unique_recipients:
        notification = Notification(
            recipient_id=recipient_id,
            sender_id=author.id,
            notification_type_id=notification_type.id,
            title=title,
            message=message,
            entity_type="ISSUE",
            entity_id=issue.id,
            is_read=False,
            read_at=None,
            is_active=True,
            created_by=author.id,
            created_at=created_at,
            updated_by=author.id,
            updated_at=created_at,
        )

        notification_repository.add_notification(db, notification)
        created_notifications.append(
            (notification, notification_type.code, notification_type.name)
        )

    return created_notifications


def create_chat_mention_notifications(
    db: Session,
    channel: Channel,
    message: Message,
    author: User,
    recipient_ids: list[int],
    created_at: datetime,
) -> list[tuple[Notification, str, str]]:
    """
    호출자(message_service)의 단일 트랜잭션 내부에서 실행된다.
    PRIVATE 채널 메시지 원문 유출을 방지하기 위해 알림 텍스트에 메시지 본문을 포함하지 않는다.
    """
    unique_recipients = sorted(
        {user_id for user_id in recipient_ids if user_id != author.id}
    )

    if not unique_recipients:
        return []

    notification_type = notification_repository.find_common_code(
        db=db,
        group_code="NOTIFICATION_TYPE",
        code="CHAT_MENTION",
    )

    if notification_type is None:
        raise HTTPException(
            status_code=500,
            detail="알림 유형 공통코드(CHAT_MENTION)를 찾을 수 없습니다.",
        )

    is_thread = message.parent_message_id is not None
    title = (
        "스레드 답글에서 멘션되었습니다"
        if is_thread
        else "채팅에서 멘션되었습니다"
    )
    body_text = (
        f"{author.name}님이 #{channel.name} 채널 스레드에서 회원님을 멘션했습니다."
        if is_thread
        else f"{author.name}님이 #{channel.name} 채널에서 회원님을 멘션했습니다."
    )

    created_notifications: list[tuple[Notification, str, str]] = []

    for recipient_id in unique_recipients:
        notification = Notification(
            recipient_id=recipient_id,
            sender_id=author.id,
            notification_type_id=notification_type.id,
            title=title,
            message=body_text,
            entity_type="CHAT_MESSAGE",
            entity_id=message.id,
            is_read=False,
            read_at=None,
            is_active=True,
            created_by=author.id,
            created_at=created_at,
            updated_by=author.id,
            updated_at=created_at,
        )

        notification_repository.add_notification(db, notification)
        created_notifications.append(
            (notification, notification_type.code, notification_type.name)
        )

    return created_notifications


def get_notifications(
    db: Session,
    recipient_id: int,
    unread_only: bool = False,
    limit: int = 20,
) -> list[dict]:
    recipient = notification_repository.find_active_user_by_id(
        db=db,
        user_id=recipient_id,
    )

    if recipient is None:
        raise HTTPException(
            status_code=400,
            detail="유효하지 않은 수신자입니다.",
        )

    safe_limit = max(1, min(limit, 100))
    rows = notification_repository.find_notifications_by_recipient(
        db=db,
        recipient_id=recipient_id,
        unread_only=unread_only,
        limit=safe_limit,
    )

    return [_serialize_notification_row(row) for row in rows]


def get_unread_notification_count(
    db: Session,
    recipient_id: int,
) -> dict:
    recipient = notification_repository.find_active_user_by_id(
        db=db,
        user_id=recipient_id,
    )

    if recipient is None:
        raise HTTPException(
            status_code=400,
            detail="유효하지 않은 수신자입니다.",
        )

    unread_count = notification_repository.count_unread_notifications_by_recipient(
        db=db,
        recipient_id=recipient_id,
    )

    return {
        "unread_count": unread_count,
    }


def mark_notification_read(
    db: Session,
    notification_id: int,
    recipient_id: int,
) -> dict:
    try:
        recipient = notification_repository.find_active_user_by_id(
            db=db,
            user_id=recipient_id,
        )

        if recipient is None:
            raise HTTPException(
                status_code=400,
                detail="유효하지 않은 수신자입니다.",
            )

        notification = notification_repository.find_notification_by_id(
            db=db,
            notification_id=notification_id,
        )

        if notification is None:
            raise HTTPException(
                status_code=404,
                detail="알림을 찾을 수 없습니다.",
            )

        if notification.recipient_id != recipient_id:
            raise HTTPException(
                status_code=403,
                detail="본인의 알림만 읽음 처리할 수 있습니다.",
            )

        if not notification.is_read:
            now = datetime.now()
            notification.is_read = True
            notification.read_at = now
            notification.updated_by = recipient_id
            notification.updated_at = now

            db.commit()
            db.refresh(notification)

        return {
            "id": notification.id,
            "recipient_id": notification.recipient_id,
            "is_read": notification.is_read,
            "read_at": notification.read_at,
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("MARK NOTIFICATION READ ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="알림 읽음 처리 중 오류가 발생했습니다.",
        )


def mark_all_notifications_read(
    db: Session,
    recipient_id: int,
) -> dict:
    try:
        recipient = notification_repository.find_active_user_by_id(
            db=db,
            user_id=recipient_id,
        )

        if recipient is None:
            raise HTTPException(
                status_code=400,
                detail="유효하지 않은 수신자입니다.",
            )

        now = datetime.now()
        updated_count = notification_repository.mark_all_unread_as_read(
            db=db,
            recipient_id=recipient_id,
            read_at=now,
        )

        db.commit()

        return {
            "recipient_id": recipient_id,
            "updated_count": updated_count,
            "read_at": now,
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("MARK ALL NOTIFICATIONS READ ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="전체 알림 읽음 처리 중 오류가 발생했습니다.",
        )
