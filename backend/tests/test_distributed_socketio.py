import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import os
import signal
import socket
import subprocess
import sys
import time
import unittest
import urllib.request

import sqlalchemy as sa

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_presence_store import RedisPresenceStore
from app.core.security import create_access_token
from tests.test_socketio_chat import _AckSocketIOClient, _http_json_raw
from tests.test_socketio_jwt_and_notifications import _http_json


BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
UVICORN_BIN = os.path.join(BACKEND_DIR, ".venv", "bin", "uvicorn")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _BackendProcess:
    """실제 독립 OS 프로세스로 실행되는 Uvicorn FastAPI + Socket.IO 인스턴스."""

    def __init__(
        self,
        instance_id: str,
        port: int,
        redis_url: str,
        key_prefix: str,
        socketio_channel: str,
        ttl_seconds: int = 15,
        heartbeat_seconds: int = 4,
        sweep_seconds: int = 2,
    ):
        self.instance_id = instance_id
        self.port = port
        self.base_url = f"http://127.0.0.1:{port}"
        self.ws_url = f"ws://127.0.0.1:{port}/socket.io/?EIO=4&transport=websocket"
        self.env = os.environ.copy()
        self.env.update(
            {
                "PRESENCE_STORE_BACKEND": "redis",
                "SOCKETIO_MANAGER_BACKEND": "redis",
                "REDIS_URL": redis_url,
                "REDIS_KEY_PREFIX": key_prefix,
                "REDIS_SOCKETIO_CHANNEL": socketio_channel,
                "REDIS_CONNECT_TIMEOUT_SECONDS": "1.0",
                "REDIS_SOCKET_TIMEOUT_SECONDS": "1.0",
                "PRESENCE_SESSION_TTL_SECONDS": str(ttl_seconds),
                "PRESENCE_HEARTBEAT_INTERVAL_SECONDS": str(heartbeat_seconds),
                "PRESENCE_SWEEP_INTERVAL_SECONDS": str(sweep_seconds),
                "SOCKETIO_PING_INTERVAL": "5",
                "SOCKETIO_PING_TIMEOUT": "5",
                "INSTANCE_ID": instance_id,
            }
        )
        self.proc: subprocess.Popen | None = None

    def start(self) -> dict:
        self.proc = subprocess.Popen(
            [
                UVICORN_BIN,
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "warning",
            ],
            cwd=BACKEND_DIR,
            env=self.env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{self.base_url}/health", timeout=1) as resp:
                    if resp.status == 200:
                        return json.loads(resp.read().decode("utf-8"))
            except Exception:
                time.sleep(0.15)
        raise RuntimeError(f"Backend {self.instance_id} on port {self.port} did not start")

    def sigkill(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            os.kill(self.proc.pid, signal.SIGKILL)
            self.proc.wait(timeout=5)
            self.proc = None

    def stop(self) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            self.proc = None


async def _wait_for_event(
    client: _AckSocketIOClient,
    predicate,
    timeout: float = 5.0,
) -> tuple[str, object]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        for ev, payload in list(client.events):
            if predicate(ev, payload):
                return ev, payload
        await asyncio.sleep(0.05)
    raise AssertionError(f"Timeout waiting for expected socket event. received={client.events}")


class DistributedMultiInstanceTest(unittest.IsolatedAsyncioTestCase):
    """
    실제 독립 OS 프로세스 2개(Backend A + Backend B)와 공통 PostgreSQL + Redis를 사용하여
    분산 채팅, 분산 Presence, SIGKILL 고아 정리, 원격 강퇴 보안, 분산 알림,
    격리된 Redis 장애/복구 시나리오(A~F)를 모두 검증한다.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.redis_url = settings.redis_url
        cls.prefix = f"relay_dist_test_{os.getpid()}_{int(time.time())}"
        cls.channel_name = f"{cls.prefix}:socketio"
        cls.store = RedisPresenceStore(
            redis_url=cls.redis_url,
            key_prefix=cls.prefix,
            session_ttl_seconds=15,
            instance_id="test-harness",
        )
        if not cls.store.ping():
            raise RuntimeError(f"Redis not reachable at {cls.redis_url}")

        with SessionLocal() as db:
            rows = db.execute(
                sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
            ).all()
            cls.original_last_seen = {int(uid): ts for uid, ts in rows}

        cls.admin_token = create_access_token(subject="1")
        cls.dev_token = create_access_token(subject="2")
        cls.hong_token = create_access_token(subject="3")

        cls.port_a = _find_free_port()
        cls.port_b = _find_free_port()
        cls.node_a = _BackendProcess(
            "node-a",
            cls.port_a,
            cls.redis_url,
            cls.prefix,
            cls.channel_name,
            ttl_seconds=4,
            heartbeat_seconds=1,
            sweep_seconds=1,
        )
        cls.node_b = _BackendProcess(
            "node-b",
            cls.port_b,
            cls.redis_url,
            cls.prefix,
            cls.channel_name,
            ttl_seconds=4,
            heartbeat_seconds=1,
            sweep_seconds=1,
        )
        cls.health_a = cls.node_a.start()
        cls.health_b = cls.node_b.start()

        cls.created_channel_ids: list[int] = []
        cls.created_issue_ids: list[int] = []

    @classmethod
    def tearDownClass(cls) -> None:
        cls.node_a.stop()
        cls.node_b.stop()
        try:
            cls.store.reset()
        except Exception:
            pass

        with SessionLocal() as db:
            for uid, orig_ts in cls.original_last_seen.items():
                db.execute(
                    sa.text("UPDATE users SET last_seen_at = :ts WHERE id = :uid"),
                    {"ts": orig_ts, "uid": uid},
                )
            if cls.created_channel_ids:
                db.execute(
                    sa.text(
                        "UPDATE channel_members SET last_read_message_id = NULL "
                        "WHERE channel_id = ANY(:ids)"
                    ),
                    {"ids": cls.created_channel_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM message_reactions "
                        "WHERE message_id IN (SELECT id FROM messages WHERE channel_id = ANY(:ids))"
                    ),
                    {"ids": cls.created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM messages WHERE channel_id = ANY(:ids)"),
                    {"ids": cls.created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channel_members WHERE channel_id = ANY(:ids)"),
                    {"ids": cls.created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channels WHERE id = ANY(:ids)"),
                    {"ids": cls.created_channel_ids},
                )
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
            db.commit()

    def _create_channel(
        self,
        base_url: str,
        token: str,
        name: str,
        channel_type: str = "PUBLIC",
        member_ids: list[int] | None = None,
    ) -> dict:
        st, ch = _http_json(
            base_url,
            "POST",
            "/api/channels",
            token=token,
            body={
                "name": name,
                "description": f"{name} 분산 테스트",
                "channel_type": channel_type,
                "member_ids": member_ids or [],
            },
        )
        self.assertEqual(st, 201)
        self.created_channel_ids.append(ch["id"])
        return ch

    async def test_01_scenario_a_distributed_chat_all_events_cross_instance(self) -> None:
        # Verify 2 distinct independent processes
        self.assertEqual(self.health_a["instance_id"], "node-a")
        self.assertEqual(self.health_b["instance_id"], "node-b")
        self.assertEqual(self.health_a["redis"], "connected")
        self.assertEqual(self.health_b["redis"], "connected")

        ch = self._create_channel(
            self.node_a.base_url, self.hong_token, "dist-chat-a", "PUBLIC", member_ids=[2]
        )

        hong_a = _AckSocketIOClient(self.node_a.ws_url)
        dev_b = _AckSocketIOClient(self.node_b.ws_url)
        dev_b_tab2 = _AckSocketIOClient(self.node_b.ws_url)
        try:
            self.assertTrue((await hong_a.connect(auth={"token": self.hong_token}))[0])
            self.assertTrue((await dev_b.connect(auth={"token": self.dev_token}))[0])
            self.assertTrue((await dev_b_tab2.connect(auth={"token": self.dev_token}))[0])
            self.assertTrue(
                (await hong_a.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )
            self.assertTrue(
                (await dev_b.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )
            await asyncio.sleep(0.2)

            # 1. Hong posts on Node A -> Dev on Node B gets chat:message:new + chat:unread:updated
            _, msg1 = _http_json(
                self.node_a.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": "노드A에서 노드B로 전송"},
            )
            await _wait_for_event(
                dev_b,
                lambda ev, p: ev == "chat:message:new" and p.get("id") == msg1["id"],
            )
            await _wait_for_event(
                dev_b_tab2,
                lambda ev, p: ev == "chat:unread:updated" and p.get("message_id") == msg1["id"],
            )

            # 2. Bidirectional: Dev posts on Node B -> Hong on Node A receives
            _, msg2 = _http_json(
                self.node_b.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.dev_token,
                body={"content": "노드B에서 노드A로 답신"},
            )
            await _wait_for_event(
                hong_a,
                lambda ev, p: ev == "chat:message:new" and p.get("id") == msg2["id"],
            )

            # 3. Edit on Node A -> Dev on Node B receives chat:message:updated
            _http_json(
                self.node_a.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg1['id']}",
                token=self.hong_token,
                body={"content": "노드A에서 수정됨"},
            )
            await _wait_for_event(
                dev_b,
                lambda ev, p: ev == "chat:message:updated"
                and p.get("id") == msg1["id"]
                and p.get("content") == "노드A에서 수정됨",
            )

            # 4. Thread reply on Node B -> Hong on Node A receives chat:thread:reply:new
            _, reply = _http_json(
                self.node_b.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages/{msg1['id']}/replies",
                token=self.dev_token,
                body={"content": "크로스노드 스레드 답글"},
            )
            await _wait_for_event(
                hong_a,
                lambda ev, p: ev == "chat:thread:reply:new"
                and (p.get("reply") or {}).get("id") == reply["id"],
            )

            # 5. Reaction on Node B -> Hong on Node A receives chat:reaction:updated
            _http_json(
                self.node_b.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg1['id']}/reactions",
                token=self.dev_token,
                body={"emoji": "👍"},
            )
            await _wait_for_event(
                hong_a,
                lambda ev, p: ev == "chat:reaction:updated"
                and p.get("message_id") == msg1["id"]
                and p.get("emoji") == "👍",
            )

            # 6. Read sync on Node A -> Dev tab 2 on Node B receives chat:read:updated
            _http_json(
                self.node_a.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/read",
                token=self.dev_token,
                body={"message_id": msg1["id"]},
            )
            await _wait_for_event(
                dev_b_tab2,
                lambda ev, p: ev == "chat:read:updated"
                and p.get("last_read_message_id") == msg1["id"],
            )

            # 7. Delete on Node A -> Dev on Node B receives chat:message:deleted & chat:unread:sync
            _http_json(
                self.node_a.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg1['id']}",
                token=self.hong_token,
            )
            await _wait_for_event(
                dev_b,
                lambda ev, p: ev == "chat:message:deleted" and p.get("id") == msg1["id"],
            )
            await _wait_for_event(
                dev_b_tab2,
                lambda ev, p: ev == "chat:unread:sync" and p.get("channel_id") == ch["id"],
            )
        finally:
            await hong_a.close()
            await dev_b.close()
            await dev_b_tab2.close()
            await asyncio.sleep(0.3)

    async def test_02_scenario_b_distributed_presence_across_nodes(self) -> None:
        self.store.reset()
        hong_a = _AckSocketIOClient(self.node_a.ws_url)
        dev_a = _AckSocketIOClient(self.node_a.ws_url)
        dev_b = _AckSocketIOClient(self.node_b.ws_url)
        try:
            self.assertTrue((await hong_a.connect(auth={"token": self.hong_token}))[0])
            await asyncio.sleep(0.2)
            hong_a.events.clear()

            # Dev connects on Node A -> ONLINE event delivered to Hong on Node A
            self.assertTrue((await dev_a.connect(auth={"token": self.dev_token}))[0])
            await _wait_for_event(
                hong_a,
                lambda ev, p: ev == "presence:updated"
                and p.get("user_id") == 2
                and p.get("status") == "ONLINE",
            )

            # Dev also connects on Node B -> NO duplicate ONLINE event, REST on both nodes agrees ONLINE!
            self.assertTrue((await dev_b.connect(auth={"token": self.dev_token}))[0])
            await asyncio.sleep(0.3)
            online_evs = [
                p
                for ev, p in hong_a.events
                if ev == "presence:updated"
                and p.get("user_id") == 2
                and p.get("status") == "ONLINE"
            ]
            self.assertEqual(len(online_evs), 1)
            _, pres_a = _http_json(self.node_a.base_url, "GET", "/api/presence/2", token=self.hong_token)
            _, pres_b = _http_json(self.node_b.base_url, "GET", "/api/presence/2", token=self.hong_token)
            self.assertEqual(pres_a["status"], "ONLINE")
            self.assertEqual(pres_b["status"], "ONLINE")

            # Disconnect Node A session -> stays ONLINE because Node B session is alive!
            await dev_a.close()
            await asyncio.sleep(0.4)
            _, pres_mid = _http_json(self.node_a.base_url, "GET", "/api/presence/2", token=self.hong_token)
            self.assertEqual(pres_mid["status"], "ONLINE")

            # Disconnect Node B (last session) -> Hong on Node A receives cross-instance OFFLINE + Last Seen!
            await dev_b.close()
            _, off_payload = await _wait_for_event(
                hong_a,
                lambda ev, p: ev == "presence:updated"
                and p.get("user_id") == 2
                and p.get("status") == "OFFLINE",
            )
            self.assertIsNotNone(off_payload["last_seen_at"])
            _, pres_end = _http_json(self.node_a.base_url, "GET", "/api/presence/2", token=self.hong_token)
            self.assertEqual(pres_end["status"], "OFFLINE")
            self.assertEqual(pres_end["last_seen_at"], off_payload["last_seen_at"])
        finally:
            await dev_a.close()
            await dev_b.close()
            await hong_a.close()
            await asyncio.sleep(0.3)

    async def test_03_scenario_d_and_e_distributed_remote_kick_security_and_notification(self) -> None:
        priv = self._create_channel(
            self.node_a.base_url, self.hong_token, "dist-priv-sec", "PRIVATE", member_ids=[2]
        )

        hong_a = _AckSocketIOClient(self.node_a.ws_url)
        dev_b_t1 = _AckSocketIOClient(self.node_b.ws_url)
        dev_b_t2 = _AckSocketIOClient(self.node_b.ws_url)
        admin_b = _AckSocketIOClient(self.node_b.ws_url)

        try:
            self.assertTrue((await hong_a.connect(auth={"token": self.hong_token}))[0])
            self.assertTrue((await dev_b_t1.connect(auth={"token": self.dev_token}))[0])
            self.assertTrue((await dev_b_t2.connect(auth={"token": self.dev_token}))[0])
            self.assertTrue((await admin_b.connect(auth={"token": self.admin_token}))[0])

            # Admin (non-member on Node B) blocked from joining PRIVATE channel room
            ack_admin = await admin_b.emit_with_ack(
                "chat:channel:join", {"channel_id": priv["id"]}
            )
            self.assertFalse(ack_admin["ok"])

            # Both of Dev's tabs on Node B join PRIVATE channel room
            self.assertTrue(
                (await dev_b_t1.emit_with_ack("chat:channel:join", {"channel_id": priv["id"]}))["ok"]
            )
            self.assertTrue(
                (await dev_b_t2.emit_with_ack("chat:channel:join", {"channel_id": priv["id"]}))["ok"]
            )

            _, seed_msg = _http_json(
                self.node_a.base_url,
                "POST",
                f"/api/channels/{priv['id']}/messages",
                token=self.hong_token,
                body={"content": "강퇴 전 메시지"},
            )
            await _wait_for_event(
                dev_b_t1,
                lambda ev, p: ev == "chat:message:new" and p.get("id") == seed_msg["id"],
            )

            # Hong kicks Dev on Node A -> Dev's tabs on Node B receive chat:channel:removed!
            st, _ = _http_json(
                self.node_a.base_url,
                "DELETE",
                f"/api/channels/{priv['id']}/members/2",
                token=self.hong_token,
            )
            self.assertEqual(st, 200)
            await _wait_for_event(
                dev_b_t1,
                lambda ev, p: ev == "chat:channel:removed" and p.get("channel_id") == priv["id"],
            )
            await _wait_for_event(
                dev_b_t2,
                lambda ev, p: ev == "chat:channel:removed" and p.get("channel_id") == priv["id"],
            )
            dev_b_t1.events.clear()
            dev_b_t2.events.clear()
            admin_b.events.clear()

            # All post-kick events from BOTH Node A & Node B MUST NEVER reach Dev or Admin!
            for url in (self.node_a.base_url, self.node_b.base_url):
                _, secret_msg = _http_json(
                    url,
                    "POST",
                    f"/api/channels/{priv['id']}/messages",
                    token=self.hong_token,
                    body={"content": f"강퇴 후 기밀 ({url})"},
                )
                _http_json(
                    url,
                    "PATCH",
                    f"/api/channels/{priv['id']}/messages/{secret_msg['id']}",
                    token=self.hong_token,
                    body={"content": "강퇴 후 기밀 수정"},
                )
                _http_json(
                    url,
                    "POST",
                    f"/api/channels/{priv['id']}/messages/{secret_msg['id']}/replies",
                    token=self.hong_token,
                    body={"content": "강퇴 후 기밀 답글"},
                )
                _http_json(
                    url,
                    "PUT",
                    f"/api/channels/{priv['id']}/messages/{secret_msg['id']}/reactions",
                    token=self.hong_token,
                    body={"emoji": "🎉"},
                )
                _http_json(
                    url,
                    "DELETE",
                    f"/api/channels/{priv['id']}/messages/{secret_msg['id']}",
                    token=self.hong_token,
                )

            await asyncio.sleep(0.5)
            blocked_events = {
                "chat:message:new",
                "chat:message:updated",
                "chat:message:deleted",
                "chat:thread:reply:new",
                "chat:reaction:updated",
                "chat:unread:updated",
                "chat:unread:sync",
            }
            for sock_label, sock in (
                ("dev_b_t1", dev_b_t1),
                ("dev_b_t2", dev_b_t2),
                ("admin_b", admin_b),
            ):
                leaked = [ev for ev, _ in sock.events if ev in blocked_events]
                self.assertEqual(leaked, [], f"{sock_label} received leaked private events: {leaked}")

            # Parallel kick (Node A) vs message send (Node B) race verification
            _http_json(
                self.node_a.base_url,
                "POST",
                f"/api/channels/{priv['id']}/members",
                token=self.hong_token,
                body={"user_id": 2},
            )
            self.assertTrue(
                (await dev_b_t1.emit_with_ack("chat:channel:join", {"channel_id": priv["id"]}))["ok"]
            )
            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_kick = loop.run_in_executor(
                    pool,
                    _http_json_raw,
                    self.node_a.base_url,
                    "DELETE",
                    f"/api/channels/{priv['id']}/members/2",
                    self.hong_token,
                    None,
                )
                f_send = loop.run_in_executor(
                    pool,
                    _http_json_raw,
                    self.node_b.base_url,
                    "POST",
                    f"/api/channels/{priv['id']}/messages",
                    self.hong_token,
                    {"content": "강퇴 경합 메시지"},
                )
                (kick_st, _), (send_st, _) = await asyncio.gather(f_kick, f_send)
            self.assertEqual(kick_st, 200)
            self.assertEqual(send_st, 201)
            await asyncio.sleep(0.3)
            dev_b_t1.events.clear()
            _http_json(
                self.node_b.base_url,
                "POST",
                f"/api/channels/{priv['id']}/messages",
                token=self.hong_token,
                body={"content": "경합 이후 절대 비노출"},
            )
            await asyncio.sleep(0.4)
            self.assertEqual(
                [ev for ev, _ in dev_b_t1.events if ev in blocked_events], []
            )

            # Scenario E — Distributed Notification: Hong mentions Dev on Node A -> Dev on Node B receives!
            _, issue = _http_json(
                self.node_a.base_url,
                "POST",
                "/api/issues",
                token=self.hong_token,
                body={
                    "application_id": 1,
                    "issue_type": "FEATURE",
                    "priority": "MEDIUM",
                    "title": "Day27 분산 알림 테스트",
                    "description": "Node A -> Node B 실시간 멘션 알림",
                },
            )
            self.created_issue_ids.append(issue["id"])
            admin_b.events.clear()
            dev_b_t1.events.clear()

            _http_json(
                self.node_a.base_url,
                "POST",
                f"/api/issues/{issue['id']}/comments",
                token=self.hong_token,
                body={
                    "content": "@김개발 분산 알림 확인",
                    "mentions": [{"target_type": "USER", "target_id": 2}],
                },
            )
            await _wait_for_event(
                dev_b_t1,
                lambda ev, p: ev == "notification:new" and p.get("entity_id") == issue["id"],
            )
            await asyncio.sleep(0.3)
            self.assertEqual(
                [ev for ev, _ in admin_b.events if ev == "notification:new"], []
            )
            _, dev_unread = _http_json(
                self.node_b.base_url, "GET", "/api/notifications/unread-count", token=self.dev_token
            )
            self.assertGreaterEqual(dev_unread["unread_count"], 1)
        finally:
            await hong_a.close()
            await dev_b_t1.close()
            await dev_b_t2.close()
            await admin_b.close()
            await asyncio.sleep(0.3)

    async def test_04_scenario_c_sigkill_orphan_cleanup_and_restart_recovery(self) -> None:
        self.store.reset()
        dev_a = _AckSocketIOClient(self.node_a.ws_url)
        admin_a = _AckSocketIOClient(self.node_a.ws_url)
        admin_b = _AckSocketIOClient(self.node_b.ws_url)
        hong_b = _AckSocketIOClient(self.node_b.ws_url)

        try:
            self.assertTrue((await hong_b.connect(auth={"token": self.hong_token}))[0])
            self.assertTrue((await dev_a.connect(auth={"token": self.dev_token}))[0])
            self.assertTrue((await admin_a.connect(auth={"token": self.admin_token}))[0])
            self.assertTrue((await admin_b.connect(auth={"token": self.admin_token}))[0])
            await asyncio.sleep(0.3)
            hong_b.events.clear()

            # SIGKILL Backend A (no disconnect handler runs!)
            self.node_a.sigkill()

            # Within TTL(4s) + sweep(1s), Backend B sweeps Dev's orphan session -> OFFLINE!
            _, off_payload = await _wait_for_event(
                hong_b,
                lambda ev, p: ev == "presence:updated"
                and p.get("user_id") == 2
                and p.get("status") == "OFFLINE",
                timeout=9.0,
            )
            self.assertIsNotNone(off_payload["last_seen_at"])

            # Admin still has an active session on Backend B (heartbeat renewed!) -> MUST stay ONLINE!
            _, admin_pres = _http_json(
                self.node_b.base_url, "GET", "/api/presence/1", token=self.hong_token
            )
            self.assertEqual(admin_pres["status"], "ONLINE")

            # Restart Backend A -> Dev reconnects to Backend A -> ONLINE again!
            self.node_a.start()
            dev_a_re = _AckSocketIOClient(self.node_a.ws_url)
            try:
                self.assertTrue((await dev_a_re.connect(auth={"token": self.dev_token}))[0])
                await _wait_for_event(
                    hong_b,
                    lambda ev, p: ev == "presence:updated"
                    and p.get("user_id") == 2
                    and p.get("status") == "ONLINE",
                )
            finally:
                await dev_a_re.close()
        finally:
            await dev_a.close()
            await admin_a.close()
            await admin_b.close()
            await hong_b.close()
            await asyncio.sleep(0.3)

    async def test_05_scenario_f_isolated_redis_outage_and_recovery(self) -> None:
        # Spin up a dedicated ephemeral Redis container so dev Relay-Redis is never disturbed
        iso_port = _find_free_port()
        container_name = f"Relay-Redis-OutageTest-{os.getpid()}"
        iso_url = f"redis://127.0.0.1:{iso_port}/0"
        iso_prefix = f"relay_iso_{os.getpid()}"
        iso_backend = _BackendProcess(
            "node-iso",
            _find_free_port(),
            iso_url,
            iso_prefix,
            f"{iso_prefix}:socketio",
            ttl_seconds=10,
            heartbeat_seconds=1,
            sweep_seconds=1,
        )

        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                container_name,
                "-p",
                f"127.0.0.1:{iso_port}:6379",
                "redis:7.4.2-alpine",
                "redis-server",
                "--save",
                "",
                "--appendonly",
                "no",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        hong_iso = _AckSocketIOClient(iso_backend.ws_url)
        dev_iso = _AckSocketIOClient(iso_backend.ws_url)
        try:
            # Wait for ephemeral Redis to accept PING
            iso_store = RedisPresenceStore(
                redis_url=iso_url, key_prefix=iso_prefix, session_ttl_seconds=10
            )
            deadline = time.time() + 10.0
            while time.time() < deadline and not iso_store.ping():
                time.sleep(0.2)
            self.assertTrue(iso_store.ping())

            health = iso_backend.start()
            self.assertEqual(health["redis"], "connected")

            ch = self._create_channel(
                iso_backend.base_url, self.hong_token, "iso-outage-ch", "PUBLIC", member_ids=[2]
            )
            self.assertTrue((await hong_iso.connect(auth={"token": self.hong_token}))[0])
            self.assertTrue((await dev_iso.connect(auth={"token": self.dev_token}))[0])
            self.assertTrue(
                (await dev_iso.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # Stop isolated Redis -> simulate real Redis outage!
            subprocess.run(
                ["docker", "stop", container_name],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # 1. Presence REST returns 503 (NO silent InMemory fallback!)
            st_pres, _ = _http_json_raw(
                iso_backend.base_url, "GET", "/api/presence", token=self.hong_token
            )
            self.assertEqual(st_pres, 503)

            # 2. Connected client receives presence:status {available: False} -> Frontend shows UNKNOWN
            await _wait_for_event(
                hong_iso,
                lambda ev, p: ev == "presence:status" and p.get("available") is False,
                timeout=6.0,
            )

            # 3. PostgreSQL business REST API STILL works & persists message!
            st_msg, saved_msg = _http_json(
                iso_backend.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": "Redis 장애 중에도 DB에 보존되는 메시지"},
            )
            self.assertEqual(st_msg, 201)

            # Restart isolated Redis -> automatic recovery!
            subprocess.run(
                ["docker", "start", container_name],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # Heartbeat detects recovery -> re-registers valid local sessions & emits available=True
            await _wait_for_event(
                hong_iso,
                lambda ev, p: ev == "presence:status" and p.get("available") is True,
                timeout=10.0,
            )

            st_rec, snap = _http_json(
                iso_backend.base_url, "GET", "/api/presence", token=self.hong_token
            )
            self.assertEqual(st_rec, 200)
            by_id = {item["user_id"]: item for item in snap["items"]}
            self.assertEqual(by_id[2]["status"], "ONLINE")
            self.assertEqual(by_id[3]["status"], "ONLINE")

            # Verify DB message from outage was preserved AND realtime chat works again!
            _, msgs = _http_json(
                iso_backend.base_url,
                "GET",
                f"/api/channels/{ch['id']}/messages",
                token=self.dev_token,
            )
            self.assertIn(saved_msg["id"], [m["id"] for m in msgs["items"]])

            _, post_rec_msg = _http_json(
                iso_backend.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": "Redis 복구 후 실시간 정상화 메시지"},
            )
            await _wait_for_event(
                dev_iso,
                lambda ev, p: ev == "chat:message:new" and p.get("id") == post_rec_msg["id"],
                timeout=6.0,
            )
        finally:
            await hong_iso.close()
            await dev_iso.close()
            iso_backend.stop()
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


if __name__ == "__main__":
    unittest.main()
