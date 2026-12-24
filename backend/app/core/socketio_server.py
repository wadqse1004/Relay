import asyncio
import logging
import time

import anyio
import socketio
from socketio.exceptions import ConnectionRefusedError

from app.core.auth import AuthError, authenticate_access_token
from app.core.database import SessionLocal

logger = logging.getLogger("relay.socketio")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

NOTIFICATION_NEW_EVENT = "notification:new"

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
)


def get_user_room(user_id: int) -> str:
    return f"user:{user_id}"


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
    logger.info("socket connect user_id=%s sid=%s", user_id, sid)


@sio.event
async def disconnect(sid: str):
    user_id = None
    try:
        session = await sio.get_session(sid)
        if isinstance(session, dict):
            user_id = session.get("user_id")
    except Exception:
        user_id = None

    logger.info("socket disconnect user_id=%s sid=%s", user_id, sid)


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
            logger.info(
                "socket disconnect expired session user_id=%s sid=%s room=%s",
                session.get("user_id"),
                sid,
                room,
            )
            await sio.disconnect(sid)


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


def _log_task_exception(
    task: asyncio.Task,
    recipient_id: int,
    notification_id: object,
) -> None:
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        return
    if exc is not None:
        logger.warning(
            "notification emit failed recipient_id=%s notification_id=%s error=%s",
            recipient_id,
            notification_id,
            repr(exc),
        )


def emit_notifications_after_commit(payloads: list[dict]) -> None:
    """
    DB commit 완료 이후에만 호출하는 best-effort 실시간 전송 함수.
    emit 실패 시 로그만 남기고 예외를 전파하지 않는다.
    """
    for payload in payloads:
        recipient_id = payload["recipient_id"]
        notification_id = payload.get("id")

        try:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

            if loop is not None:
                task = loop.create_task(emit_notification(recipient_id, payload))
                task.add_done_callback(
                    lambda t, rid=recipient_id, nid=notification_id: _log_task_exception(
                        t, rid, nid
                    )
                )
            else:
                anyio.from_thread.run(emit_notification, recipient_id, payload)
        except Exception as exc:
            logger.warning(
                "notification emit failed recipient_id=%s notification_id=%s error=%s",
                recipient_id,
                notification_id,
                repr(exc),
            )
