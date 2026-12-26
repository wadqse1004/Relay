import asyncio
import logging
import time

import anyio
import socketio
from socketio.exceptions import ConnectionRefusedError

from app.core.auth import AuthError, authenticate_access_token
from app.core.config import settings
from app.core.database import SessionLocal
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
PRESENCE_ROOM = "presence:authenticated"

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=settings.cors_origin_list,
    ping_interval=settings.socketio_ping_interval,
    ping_timeout=settings.socketio_ping_timeout,
)


def get_user_room(user_id: int) -> str:
    return f"user:{user_id}"


def get_channel_room(channel_id: int) -> str:
    return f"channel:{channel_id}"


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


def _parse_positive_int(raw_value: object) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int):
        return raw_value if raw_value > 0 else None
    if isinstance(raw_value, str) and raw_value.strip().isdigit():
        parsed = int(raw_value.strip())
        return parsed if parsed > 0 else None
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
            "presence emit user_id=%s status=%s",
            payload.get("user_id"),
            payload.get("status"),
        )
    except Exception as exc:
        logger.warning(
            "presence emit failed user_id=%s status=%s error=%s",
            payload.get("user_id"),
            payload.get("status"),
            repr(exc),
        )


async def _cleanup_presence_for_sid(
    sid: str,
    user_id: int | None = None,
) -> None:
    try:
        with SessionLocal() as db:
            payload = presence_service.handle_user_disconnected(
                db=db,
                sid=sid,
                user_id=user_id,
            )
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
    await join_user_room(sid, user_id)
    await sio.enter_room(sid, PRESENCE_ROOM)
    logger.info("socket connect user_id=%s sid=%s", user_id, sid)

    # 최초 유효 세션인 경우에만 ONLINE Presence 이벤트 발행 (중복 ONLINE 방지)
    presence_payload = presence_service.handle_user_connected(user_id, sid)
    if presence_payload is not None:
        await emit_presence_updated(presence_payload, skip_sid=sid)


@sio.event
async def disconnect(sid: str):
    user_id = None
    try:
        session = await sio.get_session(sid)
        if isinstance(session, dict):
            user_id = _parse_positive_int(session.get("user_id"))
    except Exception:
        user_id = None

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


async def _disconnect_expired_room_sessions(room: str) -> None:
    """
    연결 유지 중 JWT가 만료된 세션은 실시간 이벤트를 수신하지 못하도록
    emit 전에 만료 세션을 정리한다.
    """
    now = time.time()
    participants = list(sio.manager.get_participants("/", room))

    for sid, _ in participants:
        try:
            session = await sio.get_session(sid)
        except Exception:
            continue

        if not isinstance(session, dict):
            continue

        token_exp = session.get("token_exp")
        if isinstance(token_exp, (int, float)) and now >= token_exp:
            uid = _parse_positive_int(session.get("user_id"))
            logger.info(
                "socket disconnect expired session user_id=%s sid=%s room=%s",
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
    emit 직전 channel:{channel_id} Room 참가자 전원의 토큰 만료 여부와
    최신 DB 기반 활성 멤버십을 재검증하여, 강퇴·탈퇴·비활성화 직후
    leave_room과의 경쟁 조건으로 인한 메시지 유출을 원천 차단한다.
    """
    now = time.time()
    participants = list(sio.manager.get_participants("/", room))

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


async def emit_notification(recipient_id: int, payload: dict) -> None:
    room = get_user_room(recipient_id)
    await _disconnect_expired_room_sessions(room)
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
    최신 DB 활성 멤버 목록으로 channel:{channel_id} Room의 권한을 재검증한 뒤
    이벤트를 전송하고 활성 멤버 ID 집합을 반환한다.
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
    """
    DB commit 이후 호출되는 최상위 채팅 메시지 실시간 전송:
    1. PostgreSQL에서 최신 활성 멤버 목록 재조회 및 권한 상실 세션 즉시 제거
    2. channel:{channel_id} Room에 chat:message:new emit
    3. 발신자 외 활성 멤버의 user:{user_id} Room에 최소 미읽음 갱신 이벤트 emit
       (비공개 채널명·메시지 본문 미포함)
    """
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
        await _disconnect_expired_room_sessions(user_room)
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
            await _disconnect_expired_room_sessions(user_room)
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
    탈퇴 또는 강퇴 완료 후 해당 사용자의 모든 Socket 세션(멀티 탭/기기)에서
    channel:{channel_id} Room을 제거하고 사용자 Room으로 접근 해제 이벤트를 알린다.
    """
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

    await _disconnect_expired_room_sessions(user_room)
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
    await _disconnect_expired_room_sessions(user_room)
    await sio.emit(
        CHAT_READ_UPDATED_EVENT,
        {
            "channel_id": channel_id,
            "user_id": user_id,
            "last_read_message_id": last_read_message_id,
        },
        room=user_room,
    )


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
