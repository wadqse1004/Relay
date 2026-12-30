from datetime import datetime

from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session

from app.models.code_group import CodeGroup
from app.models.common_code import CommonCode
from app.models.message import Message
from app.models.notification import Notification
from app.models.user import User


def find_common_code(
    db: Session,
    group_code: str,
    code: str,
) -> CommonCode | None:
    stmt = (
        select(CommonCode)
        .join(CodeGroup, CodeGroup.id == CommonCode.group_id)
        .where(
            CodeGroup.code == group_code,
            CodeGroup.is_active.is_(True),
            CommonCode.code == code,
            CommonCode.is_active.is_(True),
        )
    )

    return db.scalar(stmt)


def find_active_user_by_id(
    db: Session,
    user_id: int,
) -> User | None:
    stmt = select(User).where(
        User.id == user_id,
        User.is_active.is_(True),
    )

    return db.scalar(stmt)


def add_notification(
    db: Session,
    notification: Notification,
) -> Notification:
    db.add(notification)
    db.flush()

    return notification


def find_notification_by_id(
    db: Session,
    notification_id: int,
) -> Notification | None:
    stmt = select(Notification).where(
        Notification.id == notification_id,
        Notification.is_active.is_(True),
    )

    return db.scalar(stmt)


def find_notifications_by_recipient(
    db: Session,
    recipient_id: int,
    unread_only: bool = False,
    limit: int = 20,
):
    stmt = (
        select(
            Notification,
            CommonCode.code.label("notification_type"),
            CommonCode.name.label("notification_type_name"),
            Message.channel_id.label("channel_id"),
            Message.parent_message_id.label("parent_message_id"),
        )
        .join(
            CommonCode,
            CommonCode.id == Notification.notification_type_id,
        )
        .outerjoin(
            Message,
            and_(
                Notification.entity_type == "CHAT_MESSAGE",
                Message.id == Notification.entity_id,
                Message.is_active.is_(True),
            ),
        )
        .where(
            Notification.recipient_id == recipient_id,
            Notification.is_active.is_(True),
        )
    )

    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))

    stmt = (
        stmt.order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    )

    return db.execute(stmt).all()


def count_unread_notifications_by_recipient(
    db: Session,
    recipient_id: int,
) -> int:
    stmt = (
        select(func.count(Notification.id))
        .where(
            Notification.recipient_id == recipient_id,
            Notification.is_active.is_(True),
            Notification.is_read.is_(False),
        )
    )

    return int(db.scalar(stmt) or 0)


def mark_all_unread_as_read(
    db: Session,
    recipient_id: int,
    read_at: datetime,
) -> int:
    stmt = (
        update(Notification)
        .where(
            Notification.recipient_id == recipient_id,
            Notification.is_active.is_(True),
            Notification.is_read.is_(False),
        )
        .values(
            is_read=True,
            read_at=read_at,
            updated_by=recipient_id,
            updated_at=read_at,
        )
    )

    result = db.execute(stmt)
    db.flush()

    return result.rowcount or 0
