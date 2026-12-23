import asyncio
import logging
from urllib.parse import parse_qs

import anyio
import socketio
from socketio.exceptions import ConnectionRefusedError

from app.core.database import SessionLocal
from app.repositories import notification_repository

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


def _parse_positive_int(raw_value: object) -> int | None:
    if isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, int):
        return raw_value if raw_value > 0 else None
    if isinstance(raw_value, str) and raw_value.strip().isdigit():
        parsed = int(raw_value.strip())
        return parsed if parsed > 0 else None
    return None


def _extract_user_id(auth: object, environ: dict) -> int | None:
    # TODO: JWT Socket 인증 연동 전 임시 user_id 전달 방식 (auth payload 우선)
    if isinstance(auth, dict) and "user_id" in auth:
        return _parse_positive_int(auth.get("user_id"))

    query_string = environ.get("QUERY_STRING", "")
    if query_string:
        params = parse_qs(query_string)
        raw_values = params.get("user_id")
        if raw_values:
            return _parse_positive_int(raw_values[0])

    return None


async def join_user_room(sid: str, user_id: int) -> str:
    room = get_user_room(user_id)
    await sio.enter_room(sid, room)
    logger.info("socket room join user_id=%s sid=%s room=%s", user_id, sid, room)
    return room


@sio.event
async def connect(sid: str, environ: dict, auth: object = None):
    user_id = _extract_user_id(auth, environ)

    if user_id is None:
        logger.warning("socket connect rejected: missing or invalid user_id sid=%s", sid)
        raise ConnectionRefusedError("유효한 user_id가 필요합니다.")

    with SessionLocal() as db:
        user = notification_repository.find_active_user_by_id(
            db=db,
            user_id=user_id,
        )

    if user is None:
        logger.warning("socket connect rejected: inactive or unknown user_id=%s sid=%s", user_id, sid)
        raise ConnectionRefusedError("유효하지 않거나 비활성화된 사용자입니다.")

    await sio.save_session(sid, {"user_id": user_id})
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


async def emit_notification(recipient_id: int, payload: dict) -> None:
    room = get_user_room(recipient_id)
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
