from dataclasses import dataclass
import threading
import time
from typing import Literal, Protocol

from app.core.config import settings

PresenceStatus = Literal["ONLINE", "OFFLINE"]


class PresenceStoreUnavailableError(RuntimeError):
    """Redis 등 분산 Presence 저장소에 연결할 수 없을 때 발생한다."""


@dataclass(frozen=True)
class SessionTransition:
    user_id: int
    sid: str
    previous_status: PresenceStatus
    current_status: PresenceStatus
    changed: bool
    session_count: int
    revision: int = 0
    timestamp_ms: int | None = None
    generation: int | None = None


@dataclass(frozen=True)
class ExpiredTransition:
    user_id: int
    revision: int
    timestamp_ms: int
    generation: int | None = None


class PresenceStore(Protocol):
    """
    단일 프로세스(InMemoryPresenceStore) 및 분산 환경(RedisPresenceStore) 간
    구현체 교체가 가능한 Presence 저장소 Protocol.
    """

    def add_session(
        self,
        user_id: int,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition:
        ...

    def remove_session(
        self,
        user_id: int,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition:
        ...

    def remove_sid(
        self,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition | None:
        ...

    def renew_session(
        self,
        sid: str,
        user_id: int,
        instance_id: str,
    ) -> SessionTransition | None:
        ...

    def sweep_expired(self, batch_limit: int = 200) -> list[ExpiredTransition]:
        ...

    def get_user_status(self, user_id: int) -> PresenceStatus:
        ...

    def get_online_user_ids(self) -> set[int]:
        ...

    def get_snapshot_metadata(
        self,
        user_ids: list[int] | None = None,
    ) -> tuple[set[int], dict[int, int], int | None]:
        ...

    def get_user_revision(self, user_id: int) -> int:
        ...

    def get_generation(self) -> int | None:
        ...

    def get_session_count(self, user_id: int) -> int:
        ...

    def get_user_sessions(self, user_id: int) -> set[str]:
        ...

    def ping(self) -> bool:
        ...

    def reset(self) -> None:
        ...


class InMemoryPresenceStore:
    """
    단일 프로세스 개발/테스트 모드용 원자적 In-Memory PresenceStore 구현체.
    threading.RLock으로 동시 connect / disconnect / 조회 간 상태 전이를 직렬화한다.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._user_sessions: dict[int, set[str]] = {}
        self._sid_to_user: dict[str, int] = {}
        self._revisions: dict[int, int] = {}

    def _next_revision(self, user_id: int) -> int:
        rev = self._revisions.get(user_id, 0) + 1
        self._revisions[user_id] = rev
        return rev

    def add_session(
        self,
        user_id: int,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition:
        del instance_id
        with self._lock:
            now_ms = int(time.time() * 1000)
            existing_owner = self._sid_to_user.get(sid)
            if existing_owner is not None and existing_owner != user_id:
                prev_set = self._user_sessions.get(existing_owner)
                if prev_set is not None:
                    prev_set.discard(sid)
                    if not prev_set:
                        self._user_sessions.pop(existing_owner, None)

            sessions = self._user_sessions.get(user_id)
            prev_count = len(sessions) if sessions else 0
            previous_status: PresenceStatus = (
                "ONLINE" if prev_count > 0 else "OFFLINE"
            )

            if sessions is None:
                sessions = set()
                self._user_sessions[user_id] = sessions

            sessions.add(sid)
            self._sid_to_user[sid] = user_id

            new_count = len(sessions)
            current_status: PresenceStatus = (
                "ONLINE" if new_count > 0 else "OFFLINE"
            )
            changed = previous_status != current_status
            rev = (
                self._next_revision(user_id)
                if changed
                else self._revisions.get(user_id, 0)
            )
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status=previous_status,
                current_status=current_status,
                changed=changed,
                session_count=new_count,
                revision=rev,
                timestamp_ms=now_ms,
            )

    def remove_session(
        self,
        user_id: int,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition:
        del instance_id
        with self._lock:
            now_ms = int(time.time() * 1000)
            sessions = self._user_sessions.get(user_id)
            prev_count = len(sessions) if sessions else 0
            previous_status: PresenceStatus = (
                "ONLINE" if prev_count > 0 else "OFFLINE"
            )

            if sessions is None or sid not in sessions:
                return SessionTransition(
                    user_id=user_id,
                    sid=sid,
                    previous_status=previous_status,
                    current_status=previous_status,
                    changed=False,
                    session_count=prev_count,
                    revision=self._revisions.get(user_id, 0),
                    timestamp_ms=now_ms,
                )

            sessions.discard(sid)
            if self._sid_to_user.get(sid) == user_id:
                self._sid_to_user.pop(sid, None)

            if not sessions:
                self._user_sessions.pop(user_id, None)
                new_count = 0
            else:
                new_count = len(sessions)

            current_status: PresenceStatus = (
                "ONLINE" if new_count > 0 else "OFFLINE"
            )
            changed = previous_status != current_status
            rev = (
                self._next_revision(user_id)
                if changed
                else self._revisions.get(user_id, 0)
            )
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status=previous_status,
                current_status=current_status,
                changed=changed,
                session_count=new_count,
                revision=rev,
                timestamp_ms=now_ms,
            )

    def remove_sid(
        self,
        sid: str,
        instance_id: str | None = None,
    ) -> SessionTransition | None:
        with self._lock:
            owner_id = self._sid_to_user.get(sid)
            if owner_id is None:
                return None
            return self.remove_session(owner_id, sid, instance_id=instance_id)

    def renew_session(
        self,
        sid: str,
        user_id: int,
        instance_id: str,
    ) -> SessionTransition | None:
        del sid, user_id, instance_id
        return None

    def sweep_expired(self, batch_limit: int = 200) -> list[ExpiredTransition]:
        del batch_limit
        return []

    def get_user_status(self, user_id: int) -> PresenceStatus:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            return "ONLINE" if sessions and len(sessions) > 0 else "OFFLINE"

    def get_online_user_ids(self) -> set[int]:
        with self._lock:
            return {
                uid for uid, sids in self._user_sessions.items() if len(sids) > 0
            }

    def get_snapshot_metadata(
        self,
        user_ids: list[int] | None = None,
    ) -> tuple[set[int], dict[int, int], int | None]:
        with self._lock:
            online_ids = {
                uid for uid, sids in self._user_sessions.items() if len(sids) > 0
            }
            if user_ids is None:
                revisions = dict(self._revisions)
            else:
                revisions = {uid: self._revisions.get(uid, 0) for uid in user_ids}
            return online_ids, revisions, None

    def get_user_revision(self, user_id: int) -> int:
        with self._lock:
            return self._revisions.get(user_id, 0)

    def get_generation(self) -> int | None:
        return None

    def get_session_count(self, user_id: int) -> int:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            return len(sessions) if sessions else 0

    def get_user_sessions(self, user_id: int) -> set[str]:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            return set(sessions) if sessions else set()

    def ping(self) -> bool:
        return True

    def reset(self) -> None:
        with self._lock:
            self._user_sessions.clear()
            self._sid_to_user.clear()
            self._revisions.clear()


def _build_default_presence_store() -> PresenceStore:
    if settings.is_redis_presence_enabled:
        from app.core.redis_presence_store import RedisPresenceStore

        return RedisPresenceStore(
            redis_url=settings.redis_url,
            key_prefix=settings.redis_key_prefix,
            session_ttl_seconds=settings.presence_session_ttl_seconds,
            instance_id=settings.resolved_instance_id,
            connect_timeout=settings.redis_connect_timeout_seconds,
            socket_timeout=settings.redis_socket_timeout_seconds,
        )
    return InMemoryPresenceStore()


_default_presence_store: PresenceStore = _build_default_presence_store()


def get_presence_store() -> PresenceStore:
    return _default_presence_store


def set_presence_store(store: PresenceStore) -> None:
    global _default_presence_store
    _default_presence_store = store
