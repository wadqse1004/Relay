from datetime import datetime, timezone
import logging

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.presence_store import (
    PresenceStore,
    PresenceStoreUnavailableError,
    get_presence_store,
)
from app.repositories import presence_repository

logger = logging.getLogger("relay.presence")

MAX_BATCH_USER_IDS = 500
LAST_SEEN_DB_RETRY_ATTEMPTS = 2


def format_utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        aware = dt.replace(tzinfo=timezone.utc)
    else:
        aware = dt.astimezone(timezone.utc)
    return aware.isoformat().replace("+00:00", "Z")


def _utc_from_ms(ts_ms: int | None) -> datetime:
    if ts_ms is None or ts_ms <= 0:
        return datetime.now(timezone.utc)
    return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)


def _persist_last_seen_monotonic(
    db: Session,
    user_id: int,
    timestamp_utc: datetime,
) -> bool:
    """
    조건부 단조 증가 UPDATE로 users.last_seen_at을 영속화한다.
    일시적 DB 오류 시 최대 1회 재시도하며, 실패 시 예외를 전파하지 않고 로그를 남긴다.
    """
    naive_utc = timestamp_utc.astimezone(timezone.utc).replace(tzinfo=None)
    for attempt in range(1, LAST_SEEN_DB_RETRY_ATTEMPTS + 1):
        try:
            presence_repository.update_user_last_seen(db, user_id, naive_utc)
            db.commit()
            return True
        except Exception as exc:
            db.rollback()
            logger.warning(
                "failed to persist last_seen_at user_id=%s attempt=%s/%s error=%s",
                user_id,
                attempt,
                LAST_SEEN_DB_RETRY_ATTEMPTS,
                repr(exc),
            )
    return False


def handle_user_connected(
    user_id: int,
    sid: str,
    store: PresenceStore | None = None,
    instance_id: str | None = None,
) -> dict | None:
    """
    인증된 Socket 세션 등록.
    OFFLINE -> ONLINE 최초 전환일 때만 presence:updated payload를 반환한다.
    추가 세션 연결 시에는 중복 ONLINE 이벤트를 발행하지 않는다.
    """
    active_store = store or get_presence_store()
    transition = active_store.add_session(
        user_id,
        sid,
        instance_id=instance_id or settings.resolved_instance_id,
    )
    if not transition.changed or transition.current_status != "ONLINE":
        return None

    now_iso = format_utc_iso(_utc_from_ms(transition.timestamp_ms))
    return {
        "user_id": user_id,
        "status": "ONLINE",
        "last_seen_at": None,
        "updated_at": now_iso,
        "revision": transition.revision,
        "generation": transition.generation,
    }


def handle_user_disconnected(
    db: Session,
    sid: str,
    user_id: int | None = None,
    store: PresenceStore | None = None,
    instance_id: str | None = None,
) -> dict | None:
    """
    Socket 세션 제거 및 OFFLINE 전환 처리.
    - 다른 유효 세션이 남아 있으면 ONLINE 유지 (None 반환)
    - 중복 disconnect 또는 지연된 이전 SID disconnect 시 상태 변경 없음 (None 반환)
    - 마지막 유효 세션 종료 시 PostgreSQL users.last_seen_at(UTC) 조건부 단조 갱신 후
      OFFLINE payload 반환 (영속화 도중 재연결된 경우 OFFLINE 발행 취소)
    """
    active_store = store or get_presence_store()
    owner_inst = instance_id
    if user_id is not None:
        transition = active_store.remove_session(
            user_id, sid, instance_id=owner_inst
        )
    else:
        transition = active_store.remove_sid(sid, instance_id=owner_inst)

    if transition is None or not transition.changed:
        return None

    if transition.current_status != "OFFLINE":
        return None

    resolved_user_id = transition.user_id
    event_utc = _utc_from_ms(transition.timestamp_ms)
    _persist_last_seen_monotonic(db, resolved_user_id, event_utc)

    # DB 커밋 사이에 다른 인스턴스/세션으로 재연결되었다면 지연된 OFFLINE 이벤트를 발행하지 않는다.
    try:
        if active_store.get_user_status(resolved_user_id) == "ONLINE":
            return None
    except PresenceStoreUnavailableError:
        pass

    event_iso = format_utc_iso(event_utc)
    return {
        "user_id": resolved_user_id,
        "status": "OFFLINE",
        "last_seen_at": event_iso,
        "updated_at": event_iso,
        "revision": transition.revision,
        "generation": transition.generation,
    }


def renew_local_session(
    sid: str,
    user_id: int,
    instance_id: str | None = None,
    store: PresenceStore | None = None,
) -> dict | None:
    """
    현재 인스턴스가 소유한 유효 Socket 세션의 Redis TTL을 갱신한다 (DB 미갱신).
    Redis 재시작 후 유실된 세션이 재등록되어 OFFLINE -> ONLINE으로 복구된 경우 payload 반환.
    """
    active_store = store or get_presence_store()
    transition = active_store.renew_session(
        sid=sid,
        user_id=user_id,
        instance_id=instance_id or settings.resolved_instance_id,
    )
    if transition is None or not transition.changed:
        return None

    now_iso = format_utc_iso(_utc_from_ms(transition.timestamp_ms))
    return {
        "user_id": user_id,
        "status": "ONLINE",
        "last_seen_at": None,
        "updated_at": now_iso,
        "revision": transition.revision,
        "generation": transition.generation,
    }


def sweep_expired_sessions(
    db: Session,
    batch_limit: int = 200,
    store: PresenceStore | None = None,
) -> list[dict]:
    """
    TTL이 만료된 고아 세션(예: SIGKILL/OOM 종료 인스턴스 소유 SID)을 원자적으로 정리하고,
    마지막 세션이 만료되어 OFFLINE으로 전환된 사용자에 대해 조건부 last_seen_at 갱신 및
    presence:updated payload 목록을 반환한다.
    """
    active_store = store or get_presence_store()
    expired_transitions = active_store.sweep_expired(batch_limit=batch_limit)
    if not expired_transitions:
        return []

    payloads: list[dict] = []
    for item in expired_transitions:
        event_utc = _utc_from_ms(item.timestamp_ms)
        _persist_last_seen_monotonic(db, item.user_id, event_utc)

        try:
            if active_store.get_user_status(item.user_id) == "ONLINE":
                continue
        except PresenceStoreUnavailableError:
            continue

        event_iso = format_utc_iso(event_utc)
        payloads.append(
            {
                "user_id": item.user_id,
                "status": "OFFLINE",
                "last_seen_at": event_iso,
                "updated_at": event_iso,
                "revision": item.revision,
                "generation": item.generation,
            }
        )

    return payloads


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
    target_uids = [uid for uid, _ in rows]

    try:
        online_ids, revisions, generation = active_store.get_snapshot_metadata(
            target_uids
        )
    except PresenceStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Presence 저장소(Redis)에 일시적으로 연결할 수 없습니다.",
        ) from exc

    items = []
    for uid, db_last_seen in rows:
        is_online = uid in online_ids
        items.append(
            {
                "user_id": uid,
                "status": "ONLINE" if is_online else "OFFLINE",
                "last_seen_at": None if is_online else format_utc_iso(db_last_seen),
                "revision": revisions.get(uid, 0),
                "generation": generation,
            }
        )

    return {
        "items": items,
        "server_time": format_utc_iso(datetime.now(timezone.utc)),
        "generation": generation,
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
    try:
        is_online = active_store.get_user_status(uid) == "ONLINE"
        rev = active_store.get_user_revision(uid)
        generation = active_store.get_generation()
    except PresenceStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Presence 저장소(Redis)에 일시적으로 연결할 수 없습니다.",
        ) from exc

    return {
        "user_id": uid,
        "status": "ONLINE" if is_online else "OFFLINE",
        "last_seen_at": None if is_online else format_utc_iso(db_last_seen),
        "revision": rev,
        "generation": generation,
    }
