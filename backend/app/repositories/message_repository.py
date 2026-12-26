from datetime import datetime

from sqlalchemy import Boolean, case, cast, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.common_code import CommonCode
from app.models.message import Message
from app.models.message_reaction import MessageReaction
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


def find_active_message_in_channel_for_update(
    db: Session,
    channel_id: int,
    message_id: int,
) -> Message | None:
    stmt = (
        select(Message)
        .where(
            Message.id == message_id,
            Message.channel_id == channel_id,
            Message.is_active.is_(True),
        )
        .with_for_update()
    )
    return db.scalar(stmt)


def find_active_message_in_channel_for_share(
    db: Session,
    channel_id: int,
    message_id: int,
) -> Message | None:
    stmt = (
        select(Message)
        .where(
            Message.id == message_id,
            Message.channel_id == channel_id,
            Message.is_active.is_(True),
        )
        .with_for_update(read=True)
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


def find_channel_messages_by_ids(
    db: Session,
    channel_id: int,
    message_ids: list[int],
):
    if not message_ids:
        return []
    stmt = (
        _build_message_row_query()
        .where(
            Message.channel_id == channel_id,
            Message.id.in_(message_ids),
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    return db.execute(stmt).all()


def find_channel_messages_before(
    db: Session,
    channel_id: int,
    limit: int,
    cursor_created_at: datetime | None = None,
    cursor_id: int | None = None,
):
    """일반 채널 최상위 메시지(parent_message_id IS NULL) 최신/이전 페이지 조회."""
    stmt = _build_message_row_query().where(
        Message.channel_id == channel_id,
        Message.parent_message_id.is_(None),
    )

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
    """일반 채널 최상위 메시지(parent_message_id IS NULL) 이후 페이지 조회."""
    stmt = (
        _build_message_row_query()
        .where(
            Message.channel_id == channel_id,
            Message.parent_message_id.is_(None),
            tuple_(Message.created_at, Message.id)
            > (cursor_created_at, cursor_id),
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit + 1)
    )
    return db.execute(stmt).all()


def find_thread_replies_before(
    db: Session,
    channel_id: int,
    parent_message_id: int,
    limit: int,
    cursor_created_at: datetime | None = None,
    cursor_id: int | None = None,
):
    """특정 최상위 메시지의 1단계 스레드 답글 최신/이전 페이지 조회."""
    stmt = _build_message_row_query().where(
        Message.channel_id == channel_id,
        Message.parent_message_id == parent_message_id,
    )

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


def find_thread_replies_after(
    db: Session,
    channel_id: int,
    parent_message_id: int,
    limit: int,
    cursor_created_at: datetime,
    cursor_id: int,
):
    """특정 최상위 메시지의 1단계 스레드 답글 이후 페이지 조회."""
    stmt = (
        _build_message_row_query()
        .where(
            Message.channel_id == channel_id,
            Message.parent_message_id == parent_message_id,
            tuple_(Message.created_at, Message.id)
            > (cursor_created_at, cursor_id),
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit + 1)
    )
    return db.execute(stmt).all()


def count_active_replies_by_parent_ids(
    db: Session,
    parent_ids: list[int],
) -> dict[int, int]:
    """삭제되지 않은 활성 답글 수를 배치 집계한다 (N+1 방지)."""
    if not parent_ids:
        return {}

    stmt = (
        select(
            Message.parent_message_id,
            func.count(Message.id).label("reply_count"),
        )
        .where(
            Message.parent_message_id.in_(parent_ids),
            Message.is_active.is_(True),
            Message.is_deleted.is_(False),
        )
        .group_by(Message.parent_message_id)
    )
    return {
        int(parent_id): int(count)
        for parent_id, count in db.execute(stmt).all()
        if parent_id is not None
    }


def count_active_replies_for_parent(
    db: Session,
    parent_message_id: int,
) -> int:
    counts = count_active_replies_by_parent_ids(db, [parent_message_id])
    return counts.get(parent_message_id, 0)


def find_reaction_summaries_by_message_ids(
    db: Session,
    message_ids: list[int],
    viewer_id: int | None = None,
) -> dict[int, list[dict]]:
    """
    메시지 ID 목록에 대한 활성 이모지 리액션 집계를 단일 쿼리로 조회한다 (N+1 방지).
    viewer_id가 주어지면 각 이모지별 reacted_by_me를 함께 계산한다.
    """
    if not message_ids:
        return {}

    reacted_expr = (
        func.bool_or(MessageReaction.user_id == viewer_id)
        if viewer_id is not None
        else cast(case((MessageReaction.id.is_(None), True), else_=False), Boolean)
    )

    stmt = (
        select(
            MessageReaction.message_id,
            MessageReaction.emoji,
            func.count(MessageReaction.id).label("count"),
            reacted_expr.label("reacted_by_me"),
            func.min(MessageReaction.created_at).label("first_created_at"),
        )
        .where(
            MessageReaction.message_id.in_(message_ids),
            MessageReaction.is_active.is_(True),
        )
        .group_by(MessageReaction.message_id, MessageReaction.emoji)
        .order_by(
            MessageReaction.message_id.asc(),
            func.min(MessageReaction.created_at).asc(),
            MessageReaction.emoji.asc(),
        )
    )

    result: dict[int, list[dict]] = {}
    for message_id, emoji, count, reacted_by_me, _ in db.execute(stmt).all():
        mid = int(message_id)
        result.setdefault(mid, []).append(
            {
                "emoji": emoji,
                "count": int(count),
                "reacted_by_me": bool(reacted_by_me) if viewer_id is not None else False,
            }
        )
    return result


def find_reaction_for_update(
    db: Session,
    message_id: int,
    user_id: int,
    emoji: str,
) -> MessageReaction | None:
    stmt = (
        select(MessageReaction)
        .where(
            MessageReaction.message_id == message_id,
            MessageReaction.user_id == user_id,
            MessageReaction.emoji == emoji,
        )
        .with_for_update()
    )
    return db.scalar(stmt)


def upsert_active_reaction(
    db: Session,
    message_id: int,
    user_id: int,
    emoji: str,
    now: datetime,
) -> bool:
    """
    PostgreSQL ON CONFLICT(message_id, user_id, emoji)로 동시 리액션 추가 시에도
    중복 레코드 없이 멱등하게 활성화한다.
    실제 상태가 변경(신규 생성 또는 비활성 -> 활성)되었으면 True, 이미 활성이면 False 반환.
    """
    existing = find_reaction_for_update(db, message_id, user_id, emoji)
    if existing is not None:
        if existing.is_active:
            return False
        existing.is_active = True
        existing.updated_by = user_id
        existing.updated_at = now
        db.flush()
        return True

    stmt = (
        pg_insert(MessageReaction)
        .values(
            message_id=message_id,
            user_id=user_id,
            emoji=emoji,
            is_active=True,
            created_by=user_id,
            created_at=now,
            updated_by=user_id,
            updated_at=now,
        )
        .on_conflict_do_update(
            constraint="uq_message_reactions_message_user_emoji",
            set_={
                "is_active": True,
                "updated_by": user_id,
                "updated_at": now,
            },
        )
    )
    db.execute(stmt)
    db.flush()
    return True


def deactivate_reaction(
    db: Session,
    message_id: int,
    user_id: int,
    emoji: str,
    now: datetime,
) -> bool:
    """
    활성 리액션을 비활성화한다. 이미 비활성이거나 존재하지 않으면 False(멱등) 반환.
    """
    existing = find_reaction_for_update(db, message_id, user_id, emoji)
    if existing is None or not existing.is_active:
        return False
    existing.is_active = False
    existing.updated_by = user_id
    existing.updated_at = now
    db.flush()
    return True
