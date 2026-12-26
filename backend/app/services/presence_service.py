from datetime import datetime, timezone
import logging

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.presence_store import PresenceStore, get_presence_store
from app.repositories import presence_repository

logger = logging.getLogger("relay.presence")

MAX_BATCH_USER_IDS = 500


def format_utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        aware = dt.replace(tzinfo=timezone.utc)
    else:
        aware = dt.astimezone(timezone.utc)
    return aware.isoformat().replace("+00:00", "Z")


def handle_user_connected(
    user_id: int,
    sid: str,
    store: PresenceStore | None = None,
) -> dict | None:
    """
    인증된 Socket 세션 등록.
    OFFLINE -> ONLINE 최초 전환일 때만 presence:updated payload를 반환한다.
    추가 세션 연결 시에는 중복 ONLINE 이벤트를 발행하지 않는다.
    """
    active_store = store or get_presence_store()
    transition = active_store.add_session(user_id, sid)
    if not transition.changed or transition.current_status != "ONLINE":
        return None

    now_iso = format_utc_iso(datetime.now(timezone.utc))
    return {
        "user_id": user_id,
        "status": "ONLINE",
        "last_seen_at": None,
        "updated_at": now_iso,
    }


def handle_user_disconnected(
    db: Session,
    sid: str,
    user_id: int | None = None,
    store: PresenceStore | None = None,
) -> dict | None:
    """
    Socket 세션 제거 및 OFFLINE 전환 처리.
    - 다른 유효 세션이 남아 있으면 ONLINE 유지 (None 반환)
    - 중복 disconnect 또는 지연된 이전 SID disconnect 시 상태 변경 없음 (None 반환)
    - 마지막 유효 세션 종료 시 PostgreSQL users.last_seen_at(UTC) 영속화 후
      OFFLINE payload 반환 (영속화 도중 재연결된 경우 OFFLINE 발행 취소)
    """
    active_store = store or get_presence_store()
    if user_id is not None:
        transition = active_store.remove_session(user_id, sid)
    else:
        transition = active_store.remove_sid(sid)

    if transition is None or not transition.changed:
        return None

    if transition.current_status != "OFFLINE":
        return None

    resolved_user_id = transition.user_id
    now_utc = datetime.now(timezone.utc)
    now_naive_utc = now_utc.replace(tzinfo=None)

    try:
        presence_repository.update_user_last_seen(
            db, resolved_user_id, now_naive_utc
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning(
            "failed to persist last_seen_at user_id=%s error=%s",
            resolved_user_id,
            repr(exc),
        )

    # DB 커밋 사이에 새 세션이 재연결되었다면 지연된 OFFLINE 이벤트를 발행하지 않는다.
    if active_store.get_user_status(resolved_user_id) == "ONLINE":
        return None

    now_iso = format_utc_iso(now_utc)
    return {
        "user_id": resolved_user_id,
        "status": "OFFLINE",
        "last_seen_at": now_iso,
        "updated_at": now_iso,
    }


def get_presence_snapshot(
    db: Session,
    user_ids: list[int] | None = None,
    store: PresenceStore | None = None,
) -> dict:
    active_store = store or get_presence_store()

    deduped_ids = (
        list(dict.fromkeys(user_ids))[:MAX_BATCH_USER_IDS]
        if user_ids is not None
        else None
    )
    rows = presence_repository.find_active_users_last_seen(db, deduped_ids)
    online_ids = active_store.get_online_user_ids()

    items = []
    for uid, db_last_seen in rows:
        is_online = uid in online_ids
        items.append(
            {
                "user_id": uid,
                "status": "ONLINE" if is_online else "OFFLINE",
                "last_seen_at": None if is_online else format_utc_iso(db_last_seen),
            }
        )

    return {
        "items": items,
        "server_time": format_utc_iso(datetime.now(timezone.utc)),
    }


def get_user_presence(
    db: Session,
    user_id: int,
    store: PresenceStore | None = None,
) -> dict:
    row = presence_repository.find_active_user_last_seen(db, user_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="활성 사용자를 찾을 수 없습니다.",
        )

    active_store = store or get_presence_store()
    uid, db_last_seen = row
    is_online = active_store.get_user_status(uid) == "ONLINE"
    return {
        "user_id": uid,
        "status": "ONLINE" if is_online else "OFFLINE",
        "last_seen_at": None if is_online else format_utc_iso(db_last_seen),
    }
