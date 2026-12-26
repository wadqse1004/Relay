from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.user import User


def find_active_users_last_seen(
    db: Session,
    user_ids: list[int] | None = None,
) -> list[tuple[int, datetime | None]]:
    """
    활성 사용자 디렉터리 기준(is_active=TRUE)으로 user_id 및 last_seen_at을
    단일 쿼리로 일괄 조회한다 (N+1 방지).
    """
    stmt = select(User.id, User.last_seen_at).where(User.is_active.is_(True))
    if user_ids is not None:
        if not user_ids:
            return []
        stmt = stmt.where(User.id.in_(user_ids))
    stmt = stmt.order_by(User.id.asc())
    return [(int(uid), last_seen) for uid, last_seen in db.execute(stmt).all()]


def find_active_user_last_seen(
    db: Session,
    user_id: int,
) -> tuple[int, datetime | None] | None:
    stmt = select(User.id, User.last_seen_at).where(
        User.id == user_id,
        User.is_active.is_(True),
    )
    row = db.execute(stmt).first()
    if row is None:
        return None
    return int(row[0]), row[1]


def update_user_last_seen(
    db: Session,
    user_id: int,
    last_seen_at_utc: datetime,
) -> bool:
    """
    마지막 유효 세션 종료 시각(UTC)을 갱신한다.
    Repository에서는 commit하지 않으며 Service가 트랜잭션을 관리한다.
    """
    stmt = (
        update(User)
        .where(User.id == user_id)
        .values(last_seen_at=last_seen_at_utc)
    )
    result = db.execute(stmt)
    db.flush()
    return bool(result.rowcount and result.rowcount > 0)
