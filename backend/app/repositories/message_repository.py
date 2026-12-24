from datetime import datetime

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.models.common_code import CommonCode
from app.models.message import Message
from app.models.user import User


def add_message(db: Session, message: Message) -> Message:
    db.add(message)
    db.flush()
    return message


def find_active_message_in_channel(
    db: Session,
    channel_id: int,
    message_id: int,
) -> Message | None:
    stmt = select(Message).where(
        Message.id == message_id,
        Message.channel_id == channel_id,
        Message.is_active.is_(True),
    )
    return db.scalar(stmt)


def _build_message_row_query():
    return (
        select(
            Message,
            User.name.label("sender_name"),
            User.employee_no.label("sender_employee_no"),
            CommonCode.code.label("message_type"),
        )
        .join(User, User.id == Message.sender_id)
        .join(CommonCode, CommonCode.id == Message.message_type_id)
        .where(Message.is_active.is_(True))
    )


def find_message_row_by_id(
    db: Session,
    message_id: int,
):
    stmt = _build_message_row_query().where(Message.id == message_id)
    return db.execute(stmt).first()


def find_channel_messages_before(
    db: Session,
    channel_id: int,
    limit: int,
    cursor_created_at: datetime | None = None,
    cursor_id: int | None = None,
):
    stmt = _build_message_row_query().where(Message.channel_id == channel_id)

    if cursor_created_at is not None and cursor_id is not None:
        stmt = stmt.where(
            tuple_(Message.created_at, Message.id)
            < (cursor_created_at, cursor_id)
        )

    stmt = (
        stmt.order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit + 1)
    )
    return db.execute(stmt).all()


def find_channel_messages_after(
    db: Session,
    channel_id: int,
    limit: int,
    cursor_created_at: datetime,
    cursor_id: int,
):
    stmt = (
        _build_message_row_query()
        .where(
            Message.channel_id == channel_id,
            tuple_(Message.created_at, Message.id)
            > (cursor_created_at, cursor_id),
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit + 1)
    )
    return db.execute(stmt).all()
