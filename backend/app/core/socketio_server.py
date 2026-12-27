import asyncio
import logging
import time

import anyio
import socketio
from socketio.exceptions import ConnectionRefusedError

from app.core.auth import AuthError, authenticate_access_token
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.presence_store import (
    PresenceStoreUnavailableError,
    get_presence_store,
)
from app.repositories import channel_repository, user_repository
from app.services import presence_service

logger = logging.getLogger("relay.socketio")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

NOTIFICATION_NEW_EVENT = "notification:new"
CHAT_CHANNEL_JOIN_EVENT = "chat:channel:join"
CHAT_CHANNEL_LEAVE_EVENT = "chat:channel:leave"
CHAT_MESSAGE_NEW_EVENT = "chat:message:new"
CHAT_MESSAGE_UPDATED_EVENT = "chat:message:updated"
CHAT_MESSAGE_DELETED_EVENT = "chat:message:deleted"
CHAT_THREAD_REPLY_NEW_EVENT = "chat:thread:reply:new"
CHAT_REACTION_UPDATED_EVENT = "chat:reaction:updated"
CHAT_UNREAD_UPDATED_EVENT = "chat:unread:updated"
CHAT_UNREAD_SYNC_EVENT = "chat:unread:sync"
CHAT_CHANNEL_REMOVED_EVENT = "chat:channel:removed"
CHAT_READ_UPDATED_EVENT = "chat:read:updated"
PRESENCE_UPDATED_EVENT = "presence:updated"
PRESENCE_STATUS_EVENT = "presence:status"
PRESENCE_ROOM = "presence:authenticated"

# 현재 백엔드 프로세스가 직접 보유 중인 로컬 Socket 세션(sid -> (user_id, token_exp))
# Heartbeat TTL 갱신 및 Redis 장애 복구 후 로컬 세션 재등록에 사용한다.
_local_sessions: dict[str, tuple[int, float]] = {}
_background_tasks: list[asyncio.Task] = []


def get_user_room(user_id: int) -> str:
    return f"user:{user_id}"


def get_channel_room(channel_id: int) -> str:
    return f"channel:{channel_id}"


def _parse_positive_int(raw_value: object) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int):
        return raw_value if raw_value > 0 else None
    if isinstance(raw_value, str) and raw_value.strip().isdigit():
        parsed = int(raw_value.strip())
        return parsed if parsed > 0 else None
    return None


def _parse_prefixed_room_id(room: object, prefix: str) -> int | None:
    if not isinstance(room, str) or not room.startswith(prefix):
        return None
    return _parse_positive_int(room[len(prefix) :])


class RelayAsyncRedisManager(socketio.AsyncRedisManager):
    """
    python-socketio AsyncRedisManager 확장:
    1. _publish에 타임아웃을 적용하여 Redis 응답 지연/장애 시 FastAPI 요청 블로킹을 방지한다.
    2. 원격 인스턴스에서 전달된 _handle_emit 직전에 각 노드가 자신의 로컬 Socket 세션에 대해
       PostgreSQL 활성 멤버십·활성 사용자·JWT 만료 여부를 최종 검증하여
       강퇴·탈퇴·만료 세션으로의 이벤트 유출을 원천 차단한다.
    3. relay_evict_user_channel 제어 메시지를 통해 원격 인스턴스의 대상 사용자 모든 탭을
       즉시 channel:{channel_id} Room에서 퇴출한다.
    """

    def __init__(self, url: str, channel: str, connect_timeout: float, publish_timeout: float):
        super().__init__(
            url=url,
            channel=channel,
            redis_options={
                "socket_connect_timeout": connect_timeout,
                "socket_keepalive": True,
            },
        )
        self._publish_timeout = publish_timeout

    async def _publish(self, data):
        try:
            return await asyncio.wait_for(
                super()._publish(data),
                timeout=self._publish_timeout,
            )
        except Exception as exc:
            logger.warning(
                "redis socketio publish failed channel=%s error=%s",
                self.channel,
                repr(exc),
            )
            self.connected = False
            return None

    async def publish_evict_user_channel(
        self,
        channel_id: int,
        user_id: int,
    ) -> None:
        await self._publish(
            {
                "method": "relay_evict_user_channel",
                "host_id": self.host_id,
                "channel_id": channel_id,
                "user_id": user_id,
            }
        )

    async def _handle_emit(self, message):
        room = message.get("room")
        try:
            await _guard_local_room_before_delivery(room)
        except Exception as exc:
            logger.warning(
                "local room guard failed before remote emit room=%s error=%s",
                room,
                repr(exc),
            )
        await super()._handle_emit(message)

    async def _thread(self):
        while True:
            try:
                async for message in self._listen():
                    data = None
                    if isinstance(message, dict):
                        data = message
                    else:
                        try:
                            data = self.json.loads(message)
                        except Exception:
                            pass
                    if data and "method" in data:
                        try:
                            if data["method"] == "callback":
                                await self._handle_callback(data)
                            elif data.get("host_id") != self.host_id:
                                method = data["method"]
                                if method == "emit":
                                    await self._handle_emit(data)
                                elif method == "disconnect":
                                    await self._handle_disconnect(data)
                                elif method == "enter_room":
                                    await self._handle_enter_room(data)
                                elif method == "leave_room":
                                    await self._handle_leave_room(data)
                                elif method == "close_room":
                                    await self._handle_close_room(data)
                                elif method == "relay_evict_user_channel":
                                    cid = _parse_positive_int(
                                        data.get("channel_id")
                                    )
                                    uid = _parse_positive_int(
                                        data.get("user_id")
                                    )
                                    if cid is not None and uid is not None:
                                        await _evict_local_user_from_channel(
                                            cid, uid
                                        )
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            self.server.logger.exception(
                                "Handler error in pubsub listening thread"
                            )
                self.server.logger.warning(
                    "pubsub listen() exited unexpectedly; retrying after backoff"
                )
                await asyncio.sleep(1.0)
            except asyncio.CancelledError:
                break
            except Exception:
                self.server.logger.exception(
                    "Unexpected Error in pubsub listening thread"
                )
                await asyncio.sleep(1.0)


def _create_socketio_server() -> socketio.AsyncServer:
    client_manager = None
    if settings.is_redis_socketio_enabled:
        client_manager = RelayAsyncRedisManager(
            url=settings.redis_url,
            channel=settings.redis_socketio_channel,
            connect_timeout=settings.redis_connect_timeout_seconds,
            publish_timeout=settings.redis_socket_timeout_seconds,
        )
        logger.info(
            "socketio manager initialized backend=redis channel=%s instance_id=%s",
            settings.redis_socketio_channel,
            settings.resolved_instance_id,
        )
    else:
        logger.info(
            "socketio manager initialized backend=inmemory instance_id=%s",
            settings.resolved_instance_id,
        )

    return socketio.AsyncServer(
        async_mode="asgi",
        client_manager=client_manager,
        cors_allowed_origins=settings.cors_origin_list,
        ping_interval=settings.socketio_ping_interval,
        ping_timeout=settings.socketio_ping_timeout,
    )


sio = _create_socketio_server()


def _strip_bearer_prefix(raw_token: str) -> str:
    stripped = raw_token.strip()
    if stripped.lower().startswith("bearer "):
        return stripped[7:].strip()
    return stripped


def _extract_access_token(auth: object, environ: dict) -> str | None:
    """
    Socket.IO handshake에서 JWT Access Token만 추출한다.
    클라이언트가 전달한 user_id나 query string user_id는 절대 신뢰하지 않는다.
    """
    if isinstance(auth, dict):
        raw_token = auth.get("token")
        if isinstance(raw_token, str):
            token = _strip_bearer_prefix(raw_token)
            if token:
                return token

    raw_auth_header = environ.get("HTTP_AUTHORIZATION")
    if isinstance(raw_auth_header, str):
        header_value = raw_auth_header.strip()
        if header_value.lower().startswith("bearer "):
            token = header_value[7:].strip()
            if token:
                return token

    return None


async def join_user_room(sid: str, user_id: int) -> str:
    room = get_user_room(user_id)
    await sio.enter_room(sid, room)
    logger.info("socket room join user_id=%s sid=%s room=%s", user_id, sid, room)
    return room


async def emit_presence_updated(
    payload: dict,
    skip_sid: str | None = None,
) -> None:
    """
    인증된 활성 사용자 Room(presence:authenticated)에만 best-effort로 Presence 이벤트를 발행한다.
    전송 실패 시 로그만 남기고 기존 Socket / DB 동작에 영향을 주지 않는다.
    """
    try:
        await sio.emit(
            PRESENCE_UPDATED_EVENT,
            payload,
            room=PRESENCE_ROOM,
            skip_sid=skip_sid,
        )
        logger.info(
            "presence emit user_id=%s status=%s rev=%s",
            payload.get("user_id"),
            payload.get("status"),
            payload.get("revision"),
        )
    except Exception as exc:
        logger.warning(
            "presence emit failed user_id=%s status=%s error=%s",
            payload.get("user_id"),
            payload.get("status"),
            repr(exc),
        )


async def emit_presence_status_notice(available: bool) -> None:
    """
    Redis 장애 감지 또는 복구 시 현재 연결된 로컬 클라이언트에
    실시간/Presence 가용 상태(available=False -> UNKNOWN, available=True -> REST 재동기화 트리거)를 알린다.
    """
    try:
        await sio.emit(
            PRESENCE_STATUS_EVENT,
            {"available": available, "scope": "realtime"},
            room=PRESENCE_ROOM,
        )
    except Exception as exc:
        logger.warning(
            "presence status notice failed available=%s error=%s",
            available,
            repr(exc),
        )


def _sync_cleanup_presence_for_sid(
    sid: str,
    user_id: int | None,
) -> dict | None:
    with SessionLocal() as db:
        return presence_service.handle_user_disconnected(
            db=db,
            sid=sid,
            user_id=user_id,
            instance_id=settings.resolved_instance_id,
        )


async def _cleanup_presence_for_sid(
    sid: str,
    user_id: int | None = None,
) -> None:
    _local_sessions.pop(sid, None)
    try:
        payload = await asyncio.to_thread(
            _sync_cleanup_presence_for_sid,
            sid,
            user_id,
        )
    except PresenceStoreUnavailableError as exc:
        logger.warning(
            "presence disconnect skipped (store unavailable) sid=%s user_id=%s error=%s",
            sid,
            user_id,
            repr(exc),
        )
        return
    except Exception as exc:
        logger.warning(
            "presence disconnect cleanup failed sid=%s user_id=%s error=%s",
            sid,
            user_id,
            repr(exc),
        )
        return

    if payload is not None:
        await emit_presence_updated(payload, skip_sid=sid)


async def _verify_active_socket_session(sid: str) -> int | None:
    """
    이벤트 처리 시점에 Socket 세션의 JWT 만료 여부와 사용자 활성 상태를 재검증한다.
    만료되거나 비활성화된 세션은 즉시 disconnect하고 PresenceStore에서도 정리한다.
    """
    try:
        session = await sio.get_session(sid)
    except Exception:
        return None

    if not isinstance(session, dict):
        return None

    user_id = _parse_positive_int(session.get("user_id"))
    token_exp = session.get("token_exp")

    if user_id is None:
        return None

    if isinstance(token_exp, (int, float)) and time.time() >= token_exp:
        logger.info("socket disconnect expired session user_id=%s sid=%s", user_id, sid)
        await _cleanup_presence_for_sid(sid, user_id=user_id)
        await sio.disconnect(sid)
        return None

    with SessionLocal() as db:
        user = user_repository.find_by_id(db, user_id)
        if user is None or not user.is_active:
            logger.warning(
                "socket disconnect inactive/missing user user_id=%s sid=%s",
                user_id,
                sid,
            )
            await _cleanup_presence_for_sid(sid, user_id=user_id)
            await sio.disconnect(sid)
            return None

    return user_id


@sio.event
async def connect(sid: str, environ: dict, auth: object = None):
    token = _extract_access_token(auth, environ)

    if token is None:
        logger.warning("socket connect rejected: missing access token sid=%s", sid)
        raise ConnectionRefusedError("인증 토큰이 필요합니다.")

    try:
        with SessionLocal() as db:
            user, exp_timestamp = authenticate_access_token(db, token)
            user_id = user.id
    except AuthError as exc:
        logger.warning(
            "socket connect rejected: auth failed status=%s sid=%s",
            exc.status_code,
            sid,
        )
        raise ConnectionRefusedError(exc.detail) from exc

    await sio.save_session(
        sid,
        {
            "user_id": user_id,
            "token_exp": exp_timestamp,
        },
    )
    _local_sessions[sid] = (user_id, exp_timestamp)
    await join_user_room(sid, user_id)
    await sio.enter_room(sid, PRESENCE_ROOM)
    logger.info(
        "socket connect user_id=%s sid=%s instance_id=%s",
        user_id,
        sid,
        settings.resolved_instance_id,
    )

    # 최초 유효 세션인 경우에만 ONLINE Presence 이벤트 발행 (중복 ONLINE 방지)
    # Redis 장애 시에도 기존 업무/소켓 연결을 죽이지 않고 UNKNOWN 상태로 전환되도록 허용
    try:
        presence_payload = presence_service.handle_user_connected(
            user_id,
            sid,
            instance_id=settings.resolved_instance_id,
        )
        if presence_payload is not None:
            await emit_presence_updated(presence_payload, skip_sid=sid)
    except PresenceStoreUnavailableError as exc:
        logger.warning(
            "presence connect registration unavailable user_id=%s sid=%s error=%s",
            user_id,
            sid,
            repr(exc),
        )


@sio.event
async def disconnect(sid: str):
    user_id = None
    try:
        session = await sio.get_session(sid)
        if isinstance(session, dict):
            user_id = _parse_positive_int(session.get("user_id"))
    except Exception:
        user_id = None

    if user_id is None:
        local_entry = _local_sessions.get(sid)
        if local_entry is not None:
            user_id = local_entry[0]

    await _cleanup_presence_for_sid(sid, user_id=user_id)
    logger.info("socket disconnect user_id=%s sid=%s", user_id, sid)


@sio.on(CHAT_CHANNEL_JOIN_EVENT)
async def handle_chat_channel_join(sid: str, data: object = None):
    """
    채널 Room 참여 시 JWT 세션, 활성 사용자, 채널 활성 여부,
    활성 채널 멤버십(PUBLIC 미참여자 및 PRIVATE 비멤버 모두 차단)을 서버에서 검증한다.
    """
    user_id = await _verify_active_socket_session(sid)
    if user_id is None:
        return {"ok": False, "error": "인증이 만료되었거나 유효하지 않은 사용자입니다."}

    channel_id = (
        _parse_positive_int(data.get("channel_id"))
        if isinstance(data, dict)
        else None
    )
    if channel_id is None:
        return {"ok": False, "error": "유효한 channel_id가 필요합니다."}

    with SessionLocal() as db:
        channel_row = channel_repository.find_active_channel_with_type(
            db, channel_id
        )
        if channel_row is None:
            logger.warning(
                "chat room join rejected: missing channel_id=%s user_id=%s sid=%s",
                channel_id,
                user_id,
                sid,
            )
            return {"ok": False, "error": "채널을 찾을 수 없습니다."}

        membership = channel_repository.find_active_member_with_role(
            db, channel_id, user_id
        )
        if membership is None:
            logger.warning(
                "chat room join rejected: non-member channel_id=%s user_id=%s sid=%s",
                channel_id,
                user_id,
                sid,
            )
            return {"ok": False, "error": "채널에 참여한 멤버만 입장할 수 있습니다."}

    room = get_channel_room(channel_id)
    await sio.enter_room(sid, room)
    logger.info(
        "chat room join user_id=%s channel_id=%s sid=%s room=%s",
        user_id,
        channel_id,
        sid,
        room,
    )
    return {"ok": True, "channel_id": channel_id}


@sio.on(CHAT_CHANNEL_LEAVE_EVENT)
async def handle_chat_channel_leave(sid: str, data: object = None):
    channel_id = (
        _parse_positive_int(data.get("channel_id"))
        if isinstance(data, dict)
        else None
    )
    if channel_id is None:
        return {"ok": False, "error": "유효한 channel_id가 필요합니다."}

    room = get_channel_room(channel_id)
    await sio.leave_room(sid, room)
    logger.info("chat room leave channel_id=%s sid=%s room=%s", channel_id, sid, room)
    return {"ok": True, "channel_id": channel_id}


async def _disconnect_expired_room_sessions(
    room: str,
    check_user_active: bool = False,
) -> None:
    """
    연결 유지 중 JWT가 만료되었거나 비활성화된 로컬 세션은 실시간 이벤트를
    수신하지 못하도록 emit 전에 정리한다.
    """
    now = time.time()
    participants = list(sio.manager.get_participants("/", room))
    if not participants:
        return

    user_ids_to_check: set[int] = set()
    sessions_by_sid: dict[str, dict] = {}
    for sid, _ in participants:
        try:
            session = await sio.get_session(sid)
        except Exception:
            continue
        if isinstance(session, dict):
            sessions_by_sid[sid] = session
            uid = _parse_positive_int(session.get("user_id"))
            if uid is not None:
                user_ids_to_check.add(uid)

    inactive_uids: set[int] = set()
    if check_user_active and user_ids_to_check:
        def _fetch_active_uids(uids: set[int]) -> set[int]:
            with SessionLocal() as db:
                return user_repository.find_active_user_ids(db, uids)

        active_uids = await asyncio.to_thread(
            _fetch_active_uids, user_ids_to_check
        )
        inactive_uids = user_ids_to_check - active_uids

    for sid, session in sessions_by_sid.items():
        uid = _parse_positive_int(session.get("user_id"))
        token_exp = session.get("token_exp")
        if isinstance(token_exp, (int, float)) and now >= token_exp:
            logger.info(
                "socket disconnect expired session user_id=%s sid=%s room=%s",
                uid,
                sid,
                room,
            )
            await _cleanup_presence_for_sid(sid, user_id=uid)
            await sio.disconnect(sid)
        elif uid is not None and uid in inactive_uids:
            logger.info(
                "socket disconnect inactive user user_id=%s sid=%s room=%s",
                uid,
                sid,
                room,
            )
            await _cleanup_presence_for_sid(sid, user_id=uid)
            await sio.disconnect(sid)


async def _prune_unauthorized_channel_room_sessions(
    room: str,
    active_member_ids: set[int],
) -> None:
    """
    emit 직전 channel:{channel_id} Room 로컬 참가자 전원의 토큰 만료 여부와
    최신 DB 기반 활성 멤버십을 재검증하여, 강퇴·탈퇴·비활성화 직후
    leave_room과의 경쟁 조건으로 인한 메시지 유출을 원천 차단한다.
    """
    now = time.time()
    participants = list(sio.manager.get_participants("/", room))
    if not participants:
        return

    for sid, _ in participants:
        try:
            session = await sio.get_session(sid)
        except Exception:
            await sio.leave_room(sid, room)
            continue

        if not isinstance(session, dict):
            await sio.leave_room(sid, room)
            continue

        token_exp = session.get("token_exp")
        if isinstance(token_exp, (int, float)) and now >= token_exp:
            uid = _parse_positive_int(session.get("user_id"))
            logger.info(
                "socket disconnect expired chat session user_id=%s sid=%s room=%s",
                uid,
                sid,
                room,
            )
            await _cleanup_presence_for_sid(sid, user_id=uid)
            await sio.disconnect(sid)
            continue

        user_id = _parse_positive_int(session.get("user_id"))
        if user_id is None or user_id not in active_member_ids:
            logger.info(
                "chat room evict unauthorized session user_id=%s sid=%s room=%s",
                user_id,
                sid,
                room,
            )
            await sio.leave_room(sid, room)


async def _guard_local_room_before_delivery(room: object) -> None:
    """
    분산 환경(Redis Pub/Sub)에서 원격 인스턴스의 이벤트를 수신한 직후,
    이 노드의 로컬 소켓에 전달하기 직전 최종 권한을 DB 기준으로 재검증한다.
    """
    if not isinstance(room, str):
        return

    channel_id = _parse_prefixed_room_id(room, "channel:")
    if channel_id is not None:
        if not list(sio.manager.get_participants("/", room)):
            return

        def _fetch_active_channel_members(cid: int) -> set[int]:
            with SessionLocal() as db:
                return set(
                    channel_repository.find_active_member_user_ids(db, cid)
                )

        active_member_ids = await asyncio.to_thread(
            _fetch_active_channel_members, channel_id
        )
        await _prune_unauthorized_channel_room_sessions(room, active_member_ids)
        return

    user_id = _parse_prefixed_room_id(room, "user:")
    if user_id is not None:
        await _disconnect_expired_room_sessions(room, check_user_active=True)
        return

    if room == PRESENCE_ROOM:
        await _disconnect_expired_room_sessions(room, check_user_active=False)


async def _evict_local_user_from_channel(
    channel_id: int,
    user_id: int,
) -> None:
    user_room = get_user_room(user_id)
    channel_room = get_channel_room(channel_id)
    participants = list(sio.manager.get_participants("/", user_room))
    for sid, _ in participants:
        await sio.leave_room(sid, channel_room)
        logger.info(
            "chat room removed on membership revocation user_id=%s channel_id=%s sid=%s",
            user_id,
            channel_id,
            sid,
        )


async def emit_notification(recipient_id: int, payload: dict) -> None:
    room = get_user_room(recipient_id)
    await _disconnect_expired_room_sessions(room, check_user_active=True)
    await sio.emit(
        NOTIFICATION_NEW_EVENT,
        payload,
        room=room,
    )
    logger.info(
        "notification emit recipient_id=%s notification_id=%s room=%s",
        recipient_id,
        payload.get("id"),
        room,
    )


async def _emit_to_verified_channel_room(
    channel_id: int,
    event_name: str,
    payload: dict,
) -> set[int]:
    """
    최신 DB 활성 멤버 목록으로 로컬 channel:{channel_id} Room 권한을 재검증한 뒤
    이벤트를 전송한다. 분산 환경에서는 수신 측 노드도 _handle_emit에서 동일 검증을 수행한다.
    """
    with SessionLocal() as db:
        active_member_ids = set(
            channel_repository.find_active_member_user_ids(db, channel_id)
        )

    channel_room = get_channel_room(channel_id)
    await _prune_unauthorized_channel_room_sessions(
        channel_room, active_member_ids
    )
    await sio.emit(
        event_name,
        payload,
        room=channel_room,
    )
    logger.info(
        "chat event emit event=%s channel_id=%s room=%s",
        event_name,
        channel_id,
        channel_room,
    )
    return active_member_ids


async def emit_chat_message(channel_id: int, message_payload: dict) -> None:
    active_member_ids = await _emit_to_verified_channel_room(
        channel_id, CHAT_MESSAGE_NEW_EVENT, message_payload
    )

    sender_id = message_payload.get("sender_id")
    unread_payload = {
        "channel_id": channel_id,
        "message_id": message_payload.get("id"),
        "sender_id": sender_id,
        "created_at": message_payload.get("created_at"),
    }

    for member_user_id in active_member_ids:
        if member_user_id == sender_id:
            continue
        user_room = get_user_room(member_user_id)
        await _disconnect_expired_room_sessions(user_room, check_user_active=True)
        await sio.emit(
            CHAT_UNREAD_UPDATED_EVENT,
            unread_payload,
            room=user_room,
        )


async def emit_chat_message_updated(
    channel_id: int,
    payload: dict,
) -> None:
    await _emit_to_verified_channel_room(
        channel_id, CHAT_MESSAGE_UPDATED_EVENT, payload
    )


async def emit_chat_message_deleted(
    channel_id: int,
    payload: dict,
    is_top_level: bool = True,
) -> None:
    active_member_ids = await _emit_to_verified_channel_room(
        channel_id, CHAT_MESSAGE_DELETED_EVENT, payload
    )

    if is_top_level:
        sync_payload = {"channel_id": channel_id}
        for member_user_id in active_member_ids:
            user_room = get_user_room(member_user_id)
            await _disconnect_expired_room_sessions(
                user_room, check_user_active=True
            )
            await sio.emit(
                CHAT_UNREAD_SYNC_EVENT,
                sync_payload,
                room=user_room,
            )


async def emit_chat_thread_reply(
    channel_id: int,
    payload: dict,
) -> None:
    """스레드 답글은 chat:thread:reply:new로만 전송하며 일반 채널 미읽음에는 영향을 주지 않는다."""
    await _emit_to_verified_channel_room(
        channel_id, CHAT_THREAD_REPLY_NEW_EVENT, payload
    )


async def emit_chat_reaction_updated(
    channel_id: int,
    payload: dict,
) -> None:
    await _emit_to_verified_channel_room(
        channel_id, CHAT_REACTION_UPDATED_EVENT, payload
    )


async def remove_user_from_channel_rooms(
    channel_id: int,
    user_id: int,
) -> None:
    """
    탈퇴 또는 강퇴 완료 후:
    1. 현재 인스턴스의 대상 사용자 모든 Socket 세션에서 channel:{channel_id} Room 제거
    2. 분산 환경(Redis Manager)인 경우 원격 인스턴스에도 즉시 Room 퇴출 제어 메시지 브로드캐스트
    3. user:{user_id} Room으로 chat:channel:removed 이벤트 전송 (로컬 + 원격 인스턴스 전달)
    """
    await _evict_local_user_from_channel(channel_id, user_id)

    if isinstance(sio.manager, RelayAsyncRedisManager):
        await sio.manager.publish_evict_user_channel(channel_id, user_id)

    user_room = get_user_room(user_id)
    await _disconnect_expired_room_sessions(user_room, check_user_active=True)
    await sio.emit(
        CHAT_CHANNEL_REMOVED_EVENT,
        {
            "channel_id": channel_id,
            "user_id": user_id,
        },
        room=user_room,
    )


async def emit_chat_read_updated(
    user_id: int,
    channel_id: int,
    last_read_message_id: int,
) -> None:
    user_room = get_user_room(user_id)
    await _disconnect_expired_room_sessions(user_room, check_user_active=True)
    await sio.emit(
        CHAT_READ_UPDATED_EVENT,
        {
            "channel_id": channel_id,
            "user_id": user_id,
            "last_read_message_id": last_read_message_id,
        },
        room=user_room,
    )


async def _presence_heartbeat_loop() -> None:
    """
    Redis 모드에서 현재 인스턴스가 실제로 소유 중인 유효 Socket 세션의 TTL만 주기적으로 갱신한다.
    - JWT 만료 또는 DB 비활성 사용자는 단일 배치 조회(N+1 방지)로 확인 후 즉시 disconnect한다.
    - Heartbeat마다 PostgreSQL UPDATE를 실행하지 않는다.
    - 동기 Redis/DB 호출은 asyncio.to_thread로 오프로딩하여 이벤트 루프 블로킹을 방지한다.
    - Redis 장애 감지 시 클라이언트에 available=False(UNKNOWN) 통지,
      복구 시 로컬 세션 재등록 및 available=True(실시간 전체 재동기화) 통지.
    """
    interval = max(1, settings.presence_heartbeat_interval_seconds)
    was_unavailable = False

    def _fetch_active_uids(uids: set[int]) -> set[int]:
        with SessionLocal() as db:
            return user_repository.find_active_user_ids(db, uids)

    while True:
        try:
            await asyncio.sleep(interval)
            store = get_presence_store()
            is_alive = await asyncio.to_thread(store.ping)
            if not is_alive:
                if not was_unavailable:
                    was_unavailable = True
                    logger.warning("redis presence store detected unavailable in heartbeat loop")
                    await emit_presence_status_notice(available=False)
                continue

            recovered = was_unavailable
            if recovered:
                was_unavailable = False
                logger.info("redis presence store recovered; re-registering local sessions")

            now = time.time()
            snapshot_sids = list(_local_sessions.items())
            if snapshot_sids:
                candidate_uids: set[int] = set()
                expired_entries: list[tuple[str, int]] = []
                live_entries: list[tuple[str, int]] = []
                for sid, (uid, token_exp) in snapshot_sids:
                    if now >= token_exp:
                        expired_entries.append((sid, uid))
                    else:
                        live_entries.append((sid, uid))
                        candidate_uids.add(uid)

                for sid, uid in expired_entries:
                    logger.info(
                        "heartbeat disconnecting expired session user_id=%s sid=%s",
                        uid,
                        sid,
                    )
                    await _cleanup_presence_for_sid(sid, user_id=uid)
                    await sio.disconnect(sid)

                active_uids = (
                    await asyncio.to_thread(_fetch_active_uids, candidate_uids)
                    if candidate_uids
                    else set()
                )

                for sid, uid in live_entries:
                    if uid not in active_uids:
                        logger.info(
                            "heartbeat disconnecting inactive user user_id=%s sid=%s",
                            uid,
                            sid,
                        )
                        await _cleanup_presence_for_sid(sid, user_id=uid)
                        await sio.disconnect(sid)
                        continue

                    try:
                        payload = await asyncio.to_thread(
                            presence_service.renew_local_session,
                            sid=sid,
                            user_id=uid,
                            instance_id=settings.resolved_instance_id,
                            store=store,
                        )
                        if payload is not None:
                            await emit_presence_updated(payload)
                    except PresenceStoreUnavailableError:
                        was_unavailable = True
                        await emit_presence_status_notice(available=False)
                        break

            if recovered and not was_unavailable:
                await emit_presence_status_notice(available=True)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("presence heartbeat loop error=%s", repr(exc))


async def _presence_sweep_loop() -> None:
    """
    Redis 모드에서 TTL이 만료된 고아 세션(예: SIGKILL/OOM 종료 인스턴스 소유 SID)을
    주기적으로 원자적 Lua Script로 정리하고 OFFLINE 전환 + Last Seen 갱신을 수행한다.
    """
    interval = max(1, settings.presence_sweep_interval_seconds)

    def _run_sweep() -> list[dict]:
        with SessionLocal() as db:
            return presence_service.sweep_expired_sessions(db)

    while True:
        try:
            await asyncio.sleep(interval)
            payloads = await asyncio.to_thread(_run_sweep)
            for payload in payloads:
                await emit_presence_updated(payload)
        except asyncio.CancelledError:
            raise
        except PresenceStoreUnavailableError:
            continue
        except Exception as exc:
            logger.warning("presence sweep loop error=%s", repr(exc))


async def start_presence_background_tasks() -> None:
    if not settings.is_redis_presence_enabled:
        return
    if _background_tasks:
        return
    _background_tasks.append(asyncio.create_task(_presence_heartbeat_loop()))
    _background_tasks.append(asyncio.create_task(_presence_sweep_loop()))
    logger.info(
        "started redis presence background tasks heartbeat=%ss sweep=%ss ttl=%ss",
        settings.presence_heartbeat_interval_seconds,
        settings.presence_sweep_interval_seconds,
        settings.presence_session_ttl_seconds,
    )


async def stop_presence_background_tasks() -> None:
    while _background_tasks:
        task = _background_tasks.pop()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def _log_task_exception(task: asyncio.Task, label: str) -> None:
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        return
    if exc is not None:
        logger.warning("%s failed error=%s", label, repr(exc))


def _dispatch_async_best_effort(coro_fn, *args, label: str) -> None:
    """
    DB commit 완료 이후에만 호출하는 best-effort 비동기 이벤트 전송기.
    전송 실패 시 로그만 남기고 예외를 전파하지 않아 커밋된 DB 트랜잭션을 보호한다.
    """
    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop is not None:
            task = loop.create_task(coro_fn(*args))
            task.add_done_callback(lambda t, lbl=label: _log_task_exception(t, lbl))
        else:
            anyio.from_thread.run(coro_fn, *args)
    except Exception as exc:
        logger.warning("%s failed error=%s", label, repr(exc))


def emit_notifications_after_commit(payloads: list[dict]) -> None:
    for payload in payloads:
        recipient_id = payload["recipient_id"]
        notification_id = payload.get("id")
        _dispatch_async_best_effort(
            emit_notification,
            recipient_id,
            payload,
            label=f"notification emit recipient_id={recipient_id} notification_id={notification_id}",
        )


def emit_chat_message_after_commit(
    channel_id: int,
    message_payload: dict,
) -> None:
    message_id = message_payload.get("id")
    _dispatch_async_best_effort(
        emit_chat_message,
        channel_id,
        message_payload,
        label=f"chat message emit channel_id={channel_id} message_id={message_id}",
    )


def emit_chat_message_updated_after_commit(
    channel_id: int,
    payload: dict,
) -> None:
    message_id = payload.get("id")
    _dispatch_async_best_effort(
        emit_chat_message_updated,
        channel_id,
        payload,
        label=f"chat message updated emit channel_id={channel_id} message_id={message_id}",
    )


def emit_chat_message_deleted_after_commit(
    channel_id: int,
    payload: dict,
    is_top_level: bool = True,
) -> None:
    message_id = payload.get("id")
    _dispatch_async_best_effort(
        emit_chat_message_deleted,
        channel_id,
        payload,
        is_top_level,
        label=f"chat message deleted emit channel_id={channel_id} message_id={message_id}",
    )


def emit_chat_thread_reply_after_commit(
    channel_id: int,
    payload: dict,
) -> None:
    reply_id = (payload.get("reply") or {}).get("id")
    _dispatch_async_best_effort(
        emit_chat_thread_reply,
        channel_id,
        payload,
        label=f"chat thread reply emit channel_id={channel_id} reply_id={reply_id}",
    )


def emit_chat_reaction_updated_after_commit(
    channel_id: int,
    payload: dict,
) -> None:
    message_id = payload.get("message_id")
    _dispatch_async_best_effort(
        emit_chat_reaction_updated,
        channel_id,
        payload,
        label=f"chat reaction updated emit channel_id={channel_id} message_id={message_id}",
    )


def remove_user_from_channel_rooms_after_commit(
    channel_id: int,
    user_id: int,
) -> None:
    _dispatch_async_best_effort(
        remove_user_from_channel_rooms,
        channel_id,
        user_id,
        label=f"chat room remove channel_id={channel_id} user_id={user_id}",
    )


def emit_chat_read_updated_after_commit(
    user_id: int,
    channel_id: int,
    last_read_message_id: int,
) -> None:
    _dispatch_async_best_effort(
        emit_chat_read_updated,
        user_id,
        channel_id,
        last_read_message_id,
        label=f"chat read emit user_id={user_id} channel_id={channel_id}",
    )
