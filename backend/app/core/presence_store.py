from dataclasses import dataclass
import threading
from typing import Literal, Protocol

PresenceStatus = Literal["ONLINE", "OFFLINE"]


@dataclass(frozen=True)
class SessionTransition:
    user_id: int
    sid: str
    previous_status: PresenceStatus
    current_status: PresenceStatus
    changed: bool
    session_count: int


class PresenceStore(Protocol):
    """
    Day 27 Redis 분산 Presence 전환을 고려한 저장소 추상화 Protocol.
    Socket.IO 핸들러 및 PresenceService는 구체적인 자료구조(In-Memory / Redis)에
    직접 의존하지 않고 이 Protocol을 통해서만 세션을 관리한다.
    """

    def add_session(self, user_id: int, sid: str) -> SessionTransition:
        ...

    def remove_session(self, user_id: int, sid: str) -> SessionTransition:
        ...

    def remove_sid(self, sid: str) -> SessionTransition | None:
        ...

    def get_user_status(self, user_id: int) -> PresenceStatus:
        ...

    def get_online_user_ids(self) -> set[int]:
        ...

    def get_session_count(self, user_id: int) -> int:
        ...

    def get_user_sessions(self, user_id: int) -> set[str]:
        ...

    def reset(self) -> None:
        ...


class InMemoryPresenceStore:
    """
    단일 프로세스 환경용 원자적 In-Memory PresenceStore 구현체.
    threading.RLock으로 동시 connect / disconnect / 조회 간 상태 전이를 직렬화한다.
    프로세스 재시작 시 빈 상태로 초기화되므로 오래된 ONLINE 상태가 영구 잔존하지 않는다.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._user_sessions: dict[int, set[str]] = {}
        self._sid_to_user: dict[str, int] = {}

    def add_session(self, user_id: int, sid: str) -> SessionTransition:
        with self._lock:
            # 혹시 동일 SID가 다른 사용자에 잔존해 있었다면 안전하게 정리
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
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status=previous_status,
                current_status=current_status,
                changed=previous_status != current_status,
                session_count=new_count,
            )

    def remove_session(self, user_id: int, sid: str) -> SessionTransition:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            prev_count = len(sessions) if sessions else 0
            previous_status: PresenceStatus = (
                "ONLINE" if prev_count > 0 else "OFFLINE"
            )

            if sessions is None or sid not in sessions:
                # 이미 제거되었거나 지연된 이전 SID의 disconnect -> 신규 세션에 영향 없음
                return SessionTransition(
                    user_id=user_id,
                    sid=sid,
                    previous_status=previous_status,
                    current_status=previous_status,
                    changed=False,
                    session_count=prev_count,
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
            return SessionTransition(
                user_id=user_id,
                sid=sid,
                previous_status=previous_status,
                current_status=current_status,
                changed=previous_status != current_status,
                session_count=new_count,
            )

    def remove_sid(self, sid: str) -> SessionTransition | None:
        with self._lock:
            owner_id = self._sid_to_user.get(sid)
            if owner_id is None:
                return None
            return self.remove_session(owner_id, sid)

    def get_user_status(self, user_id: int) -> PresenceStatus:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            return "ONLINE" if sessions and len(sessions) > 0 else "OFFLINE"

    def get_online_user_ids(self) -> set[int]:
        with self._lock:
            return {
                uid for uid, sids in self._user_sessions.items() if len(sids) > 0
            }

    def get_session_count(self, user_id: int) -> int:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            return len(sessions) if sessions else 0

    def get_user_sessions(self, user_id: int) -> set[str]:
        with self._lock:
            sessions = self._user_sessions.get(user_id)
            return set(sessions) if sessions else set()

    def reset(self) -> None:
        with self._lock:
            self._user_sessions.clear()
            self._sid_to_user.clear()


_default_presence_store: PresenceStore = InMemoryPresenceStore()


def get_presence_store() -> PresenceStore:
    return _default_presence_store


def set_presence_store(store: PresenceStore) -> None:
    global _default_presence_store
    _default_presence_store = store
