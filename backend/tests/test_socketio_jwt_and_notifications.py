import asyncio
from datetime import datetime, timedelta, timezone
import json
import socket
import threading
import time
import unittest
import urllib.request

from jose import jwt
import sqlalchemy as sa
import uvicorn
import websockets

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import create_access_token, hash_password
from app.main import app as asgi_app


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _TestServer:
    def __init__(self):
        self.port = _find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.ws_url = f"ws://127.0.0.1:{self.port}/socket.io/?EIO=4&transport=websocket"
        config = uvicorn.Config(
            asgi_app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self) -> None:
        self.thread.start()
        deadline = time.time() + 10.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{self.base_url}/health", timeout=1) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("Socket test server did not start in time")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=5)


def _http_json(
    base_url: str,
    method: str,
    path: str,
    token: str,
    body: dict | None = None,
) -> tuple[int, object]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=data,
        headers=headers,
        method=method,
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else None


class _RawSocketIOClient:
    """
    추가 의존성 없이 websockets(EIO=4, Socket.IO v4)로 실제 Socket.IO 핸드셰이크,
    인증 거부(44), 이벤트 수신(42), 서버 강제 종료(41/close)를 검증하는 테스트 클라이언트.
    """

    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.ws = None
        self.events: list[tuple[str, object]] = []
        self.disconnected = asyncio.Event()
        self._reader_task: asyncio.Task | None = None

    async def connect(
        self,
        auth: dict | None = None,
        extra_query: str = "",
        headers: dict | None = None,
    ) -> tuple[bool, str]:
        url = f"{self.ws_url}{extra_query}"
        self.ws = await websockets.connect(url, additional_headers=headers or {})

        # Engine.IO OPEN packet ("0{...}")
        open_pkt = await asyncio.wait_for(self.ws.recv(), timeout=5)
        if not isinstance(open_pkt, str) or not open_pkt.startswith("0"):
            await self.close()
            return False, f"unexpected open packet: {open_pkt}"

        # Send Socket.IO CONNECT packet ("40" or "40{json}")
        connect_pkt = "40" + (json.dumps(auth) if auth is not None else "")
        await self.ws.send(connect_pkt)

        # Wait for Socket.IO CONNECT ACK ("40{...}") or CONNECT ERROR ("44{...}")
        reply = await asyncio.wait_for(self.ws.recv(), timeout=5)
        if isinstance(reply, str) and reply.startswith("40"):
            self._reader_task = asyncio.create_task(self._read_loop())
            return True, reply
        if isinstance(reply, str) and reply.startswith("44"):
            await self.close()
            return False, reply

        await self.close()
        return False, str(reply)

    async def _read_loop(self) -> None:
        assert self.ws is not None
        try:
            async for msg in self.ws:
                if not isinstance(msg, str):
                    continue
                if msg == "2":
                    # Engine.IO ping -> pong
                    await self.ws.send("3")
                elif msg.startswith("42"):
                    payload = json.loads(msg[2:])
                    if isinstance(payload, list) and len(payload) >= 2:
                        self.events.append((payload[0], payload[1]))
                elif msg.startswith("41") or msg == "1":
                    # Socket.IO or Engine.IO disconnect
                    self.disconnected.set()
                    break
        except websockets.ConnectionClosed:
            self.disconnected.set()
        except asyncio.CancelledError:
            raise
        finally:
            self.disconnected.set()

    async def close(self) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
            self._reader_task = None
        if self.ws is not None:
            try:
                await self.ws.close()
            except Exception:
                pass
            self.ws = None


class SocketIOJwtAndNotificationTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _TestServer()
        cls.srv.start()
        cls.base_url = cls.srv.base_url
        cls.ws_url = cls.srv.ws_url
        cls.admin_token = create_access_token(subject="1")
        cls.dev_token = create_access_token(subject="2")
        cls.hong_token = create_access_token(subject="3")
        cls.created_issue_ids: list[int] = []
        cls.created_user_ids: list[int] = []

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            with SessionLocal() as db:
                if cls.created_issue_ids:
                    db.execute(
                        sa.text(
                            "DELETE FROM notifications "
                            "WHERE entity_type = 'ISSUE' AND entity_id = ANY(:ids)"
                        ),
                        {"ids": cls.created_issue_ids},
                    )
                    db.execute(
                        sa.text("DELETE FROM issue_comments WHERE issue_id = ANY(:ids)"),
                        {"ids": cls.created_issue_ids},
                    )
                    db.execute(
                        sa.text("DELETE FROM issue_histories WHERE issue_id = ANY(:ids)"),
                        {"ids": cls.created_issue_ids},
                    )
                    db.execute(
                        sa.text("DELETE FROM issues WHERE id = ANY(:ids)"),
                        {"ids": cls.created_issue_ids},
                    )
                if cls.created_user_ids:
                    db.execute(
                        sa.text("DELETE FROM users WHERE id = ANY(:ids)"),
                        {"ids": cls.created_user_ids},
                    )
                db.commit()
        finally:
            cls.srv.stop()

    async def test_01_socket_rejects_invalid_missing_forged_expired_and_inactive(self) -> None:
        # 1. Missing token
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(auth=None)
        self.assertFalse(ok, f"Expected reject without token, got {reply}")

        # 2. Legacy auth.user_id without token
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(auth={"user_id": 2})
        self.assertFalse(ok, f"Expected reject with auth.user_id only, got {reply}")

        # 3. Query string user_id without token
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(
            auth=None, extra_query="&user_id=2"
        )
        self.assertFalse(ok, f"Expected reject with query user_id, got {reply}")

        # 4. Forged JWT
        forged = jwt.encode(
            {"sub": "2", "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            "bad-secret",
            algorithm=settings.jwt_algorithm,
        )
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(auth={"token": forged})
        self.assertFalse(ok, f"Expected reject with forged token, got {reply}")

        # 5. Expired JWT
        expired = create_access_token(subject="2", expires_delta=timedelta(seconds=-5))
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(auth={"token": expired})
        self.assertFalse(ok, f"Expected reject with expired token, got {reply}")

        # 6. Wrong token type ("refresh")
        refresh_like = jwt.encode(
            {"sub": "2", "type": "refresh", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(auth={"token": refresh_like})
        self.assertFalse(ok, f"Expected reject with refresh token, got {reply}")

        # 7. Inactive user JWT
        with SessionLocal() as db:
            uid = db.execute(
                sa.text(
                    "INSERT INTO users (employee_no, email, password_hash, name, department_id, is_active) "
                    "VALUES ('TMPSOCK1', 'tmpsock1@relay.local', :pw, '비활성소켓', 3, FALSE) RETURNING id"
                ),
                {"pw": hash_password("testpass123")},
            ).scalar()
            db.commit()
            self.created_user_ids.append(int(uid))

        inactive_token = create_access_token(subject=str(uid))
        ok, reply = await _RawSocketIOClient(self.ws_url).connect(auth={"token": inactive_token})
        self.assertFalse(ok, f"Expected reject for inactive user, got {reply}")

    async def test_02_socket_user_isolation_and_spoofed_user_id_ignored(self) -> None:
        status, issue = _http_json(
            self.base_url,
            "POST",
            "/api/issues",
            token=self.hong_token,
            body={
                "application_id": 1,
                "issue_type": "FEATURE",
                "priority": "MEDIUM",
                "title": "Socket JWT 격리 테스트 이슈",
                "description": "다중 사용자 실시간 격리 검증",
            },
        )
        self.assertEqual(status, 201)
        issue_id = issue["id"]
        self.created_issue_ids.append(issue_id)

        dev_client = _RawSocketIOClient(self.ws_url)
        admin_client = _RawSocketIOClient(self.ws_url)
        spoof_hong_client = _RawSocketIOClient(self.ws_url)

        try:
            ok1, r1 = await dev_client.connect(auth={"token": self.dev_token})
            ok2, r2 = await admin_client.connect(auth={"token": self.admin_token})
            # 홍길동 passes user_id=2 alongside own JWT -> server MUST ignore user_id=2!
            ok3, r3 = await spoof_hong_client.connect(
                auth={"token": self.hong_token, "user_id": 2}
            )
            self.assertTrue(ok1, r1)
            self.assertTrue(ok2, r2)
            self.assertTrue(ok3, r3)

            # 홍길동 mentions 김개발 (id=2)
            status, _ = _http_json(
                self.base_url,
                "POST",
                f"/api/issues/{issue_id}/comments",
                token=self.hong_token,
                body={
                    "content": "@김개발 실시간 테스트",
                    "mentions": [{"target_type": "USER", "target_id": 2}],
                },
            )
            self.assertEqual(status, 201)

            await asyncio.sleep(0.5)

            dev_notifs = [p for ev, p in dev_client.events if ev == "notification:new"]
            admin_notifs = [p for ev, p in admin_client.events if ev == "notification:new"]
            spoof_notifs = [p for ev, p in spoof_hong_client.events if ev == "notification:new"]

            self.assertEqual(len(dev_notifs), 1)
            self.assertEqual(dev_notifs[0]["recipient_id"], 2)
            self.assertEqual(dev_notifs[0]["entity_id"], issue_id)
            self.assertEqual(len(admin_notifs), 0)
            self.assertEqual(len(spoof_notifs), 0)

            # 관리자(MANAGER/SYSTEM_ADMIN)가 @all 멘션 -> 김개발과 홍길동 각 1건 수신, 작성자 본인(관리자)은 미수신
            status, _ = _http_json(
                self.base_url,
                "POST",
                f"/api/issues/{issue_id}/comments",
                token=self.admin_token,
                body={
                    "content": "@all 전체 공지",
                    "mentions": [{"target_type": "ALL", "target_id": None}],
                },
            )
            self.assertEqual(status, 201)

            await asyncio.sleep(0.5)

            dev_notifs = [p for ev, p in dev_client.events if ev == "notification:new"]
            admin_notifs = [p for ev, p in admin_client.events if ev == "notification:new"]
            spoof_notifs = [p for ev, p in spoof_hong_client.events if ev == "notification:new"]

            self.assertEqual(len(dev_notifs), 2)
            self.assertEqual(len(admin_notifs), 0)
            self.assertEqual(len(spoof_notifs), 1)
            self.assertEqual(spoof_notifs[0]["recipient_id"], 3)
        finally:
            await dev_client.close()
            await admin_client.close()
            await spoof_hong_client.close()

    async def test_03_mid_connection_token_expiration_disconnects_before_emit(self) -> None:
        status, issue = _http_json(
            self.base_url,
            "POST",
            "/api/issues",
            token=self.hong_token,
            body={
                "application_id": 1,
                "issue_type": "INQUIRY",
                "priority": "LOW",
                "title": "Socket 만료 차단 테스트",
                "description": "연결 중 토큰 만료 처리 검증",
            },
        )
        self.assertEqual(status, 201)
        issue_id = issue["id"]
        self.created_issue_ids.append(issue_id)

        short_dev_token = create_access_token(subject="2", expires_delta=timedelta(seconds=2))
        client = _RawSocketIOClient(self.ws_url)

        try:
            ok, reply = await client.connect(auth={"token": short_dev_token})
            self.assertTrue(ok, reply)

            # Wait past token expiration
            await asyncio.sleep(2.5)

            status, _ = _http_json(
                self.base_url,
                "POST",
                f"/api/issues/{issue_id}/comments",
                token=self.hong_token,
                body={
                    "content": "@김개발 만료 후 멘션",
                    "mentions": [{"target_type": "USER", "target_id": 2}],
                },
            )
            self.assertEqual(status, 201)

            await asyncio.wait_for(client.disconnected.wait(), timeout=3.0)
            await asyncio.sleep(0.3)

            notifs = [p for ev, p in client.events if ev == "notification:new"]
            self.assertEqual(len(notifs), 0)
        finally:
            await client.close()

    async def test_04_offline_mention_saved_in_db_and_recovered_after_reconnect(self) -> None:
        status, issue = _http_json(
            self.base_url,
            "POST",
            "/api/issues",
            token=self.hong_token,
            body={
                "application_id": 1,
                "issue_type": "BUG",
                "priority": "URGENT",
                "title": "오프라인 알림 복구 테스트",
                "description": "연결 끊김 중 생성된 알림 REST 복구 검증",
            },
        )
        self.assertEqual(status, 201)
        issue_id = issue["id"]
        self.created_issue_ids.append(issue_id)

        # Connect and immediately disconnect 김개발 (simulating offline)
        dev_client = _RawSocketIOClient(self.ws_url)
        ok, reply = await dev_client.connect(auth={"token": self.dev_token})
        self.assertTrue(ok, reply)
        await dev_client.close()

        # While 김개발 is offline, 홍길동 mentions 김개발
        status, _ = _http_json(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.hong_token,
            body={
                "content": "@김개발 오프라인 멘션",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        self.assertEqual(status, 201)

        # Reconnect 김개발 with valid JWT and recover via REST
        dev_client_reconnected = _RawSocketIOClient(self.ws_url)
        try:
            ok, reply = await dev_client_reconnected.connect(auth={"token": self.dev_token})
            self.assertTrue(ok, reply)

            status, notifs = _http_json(
                self.base_url,
                "GET",
                "/api/notifications?limit=30",
                token=self.dev_token,
            )
            self.assertEqual(status, 200)
            recovered = [n for n in notifs if n["entity_id"] == issue_id]
            self.assertEqual(len(recovered), 1)
            self.assertFalse(recovered[0]["is_read"])

            status, count_res = _http_json(
                self.base_url,
                "GET",
                "/api/notifications/unread-count",
                token=self.dev_token,
            )
            self.assertEqual(status, 200)
            self.assertGreaterEqual(count_res["unread_count"], 1)
        finally:
            await dev_client_reconnected.close()


if __name__ == "__main__":
    unittest.main()
