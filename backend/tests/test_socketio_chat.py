import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
import re
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import sqlalchemy as sa
import websockets

from app.core import socketio_server
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.repositories import message_repository
from tests.test_socketio_jwt_and_notifications import _TestServer, _http_json


class _AckSocketIOClient:
    """
    websockets 기반 Engine.IO v4 / Socket.IO v4 테스트 클라이언트.
    ack 패킷(42<id>[event, payload] -> 43<id>[ack]) 및 이벤트 수신을 지원한다.
    """

    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.ws = None
        self.events: list[tuple[str, object]] = []
        self.disconnected = asyncio.Event()
        self._reader_task: asyncio.Task | None = None
        self._ack_seq = 0
        self._pending_acks: dict[int, asyncio.Future] = {}

    async def connect(self, auth: dict | None = None) -> tuple[bool, str]:
        self.ws = await websockets.connect(self.ws_url)

        open_pkt = await asyncio.wait_for(self.ws.recv(), timeout=5)
        if not isinstance(open_pkt, str) or not open_pkt.startswith("0"):
            await self.close()
            return False, f"unexpected open packet: {open_pkt}"

        connect_pkt = "40" + (json.dumps(auth) if auth is not None else "")
        await self.ws.send(connect_pkt)

        reply = await asyncio.wait_for(self.ws.recv(), timeout=5)
        if isinstance(reply, str) and reply.startswith("40"):
            self._reader_task = asyncio.create_task(self._read_loop())
            return True, reply
        if isinstance(reply, str) and reply.startswith("44"):
            await self.close()
            return False, reply

        await self.close()
        return False, str(reply)

    async def emit(self, event: str, payload: dict) -> None:
        assert self.ws is not None
        await self.ws.send("42" + json.dumps([event, payload]))

    async def emit_with_ack(
        self, event: str, payload: dict, timeout: float = 5.0
    ) -> object:
        assert self.ws is not None
        self._ack_seq += 1
        ack_id = self._ack_seq
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending_acks[ack_id] = fut

        await self.ws.send(f"42{ack_id}" + json.dumps([event, payload]))
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self._pending_acks.pop(ack_id, None)

    async def _read_loop(self) -> None:
        assert self.ws is not None
        ack_re = re.compile(r"^43(\d+)(.*)$")
        event_re = re.compile(r"^42\d*(\[.*)$")
        try:
            async for msg in self.ws:
                if not isinstance(msg, str):
                    continue
                if msg == "2":
                    await self.ws.send("3")
                elif msg.startswith("43"):
                    m = ack_re.match(msg)
                    if m:
                        ack_id = int(m.group(1))
                        raw_body = m.group(2)
                        parsed = json.loads(raw_body) if raw_body else []
                        val = parsed[0] if isinstance(parsed, list) and parsed else parsed
                        fut = self._pending_acks.get(ack_id)
                        if fut and not fut.done():
                            fut.set_result(val)
                elif msg.startswith("42"):
                    m = event_re.match(msg)
                    if m:
                        payload = json.loads(m.group(1))
                        if isinstance(payload, list) and len(payload) >= 2:
                            self.events.append((payload[0], payload[1]))
                elif msg.startswith("41") or msg == "1":
                    self.disconnected.set()
                    break
        except websockets.ConnectionClosed:
            self.disconnected.set()
        except asyncio.CancelledError:
            raise
        finally:
            self.disconnected.set()
            for fut in self._pending_acks.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("socket disconnected"))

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


def _http_json_raw(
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
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw) if raw else None
        except Exception:
            return exc.code, raw


class SocketIOChatTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _TestServer()
        cls.srv.start()
        cls.base_url = cls.srv.base_url
        cls.ws_url = cls.srv.ws_url
        cls.admin_token = create_access_token(subject="1")
        cls.dev_token = create_access_token(subject="2")
        cls.hong_token = create_access_token(subject="3")
        cls.created_channel_ids: list[int] = []

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            with SessionLocal() as db:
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
                    db.commit()
        finally:
            cls.srv.stop()

    def _create_channel(
        self,
        token: str,
        name: str,
        channel_type: str = "PUBLIC",
        member_ids: list[int] | None = None,
    ) -> dict:
        status, ch = _http_json(
            self.base_url,
            "POST",
            "/api/channels",
            token=token,
            body={
                "name": name,
                "description": f"{name} 테스트",
                "channel_type": channel_type,
                "member_ids": member_ids or [],
            },
        )
        self.assertEqual(status, 201)
        self.created_channel_ids.append(ch["id"])
        return ch

    async def test_01_reject_missing_expired_and_mid_session_expired_join(self) -> None:
        # Missing / expired token rejected at connect
        ok, _ = await _AckSocketIOClient(self.ws_url).connect(auth=None)
        self.assertFalse(ok)
        expired_token = create_access_token(subject="2", expires_delta=timedelta(seconds=-5))
        ok, _ = await _AckSocketIOClient(self.ws_url).connect(auth={"token": expired_token})
        self.assertFalse(ok)

        ch = self._create_channel(self.hong_token, "sio-exp-ch", member_ids=[2])

        # Mid-session expired token rejected on chat:channel:join & disconnected
        short_dev = create_access_token(subject="2", expires_delta=timedelta(seconds=2))
        client = _AckSocketIOClient(self.ws_url)
        try:
            ok, reply = await client.connect(auth={"token": short_dev})
            self.assertTrue(ok, reply)
            await asyncio.sleep(2.4)

            # Mid-session expired token rejected & disconnected on chat:channel:join
            try:
                ack = await client.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]})
                self.assertIsInstance(ack, dict)
                self.assertFalse(ack["ok"])
            except ConnectionError:
                pass
            await asyncio.wait_for(client.disconnected.wait(), timeout=3.0)
        finally:
            await client.close()

    async def test_02_non_member_blocked_from_public_and_private_rooms(self) -> None:
        public_ch = self._create_channel(self.hong_token, "sio-pub-nonmember", "PUBLIC")
        private_ch = self._create_channel(self.hong_token, "sio-priv-nonmember", "PRIVATE")

        dev_client = _AckSocketIOClient(self.ws_url)
        try:
            ok, reply = await dev_client.connect(auth={"token": self.dev_token})
            self.assertTrue(ok, reply)

            pub_ack = await dev_client.emit_with_ack(
                "chat:channel:join", {"channel_id": public_ch["id"]}
            )
            self.assertFalse(pub_ack["ok"])
            self.assertIn("멤버", pub_ack.get("error", ""))

            priv_ack = await dev_client.emit_with_ack(
                "chat:channel:join", {"channel_id": private_ch["id"]}
            )
            self.assertFalse(priv_ack["ok"])
            self.assertIn("멤버", priv_ack.get("error", ""))

            # Send messages in both channels -> non-member must receive 0 events
            _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{public_ch['id']}/messages",
                token=self.hong_token,
                body={"content": "공개 채널 비멤버 미노출 테스트"},
            )
            _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{private_ch['id']}/messages",
                token=self.hong_token,
                body={"content": "비공개 채널 기밀 메시지"},
            )

            await asyncio.sleep(0.4)
            self.assertEqual(len(dev_client.events), 0)
        finally:
            await dev_client.close()

    async def test_03_channel_isolation_and_minimal_unread_payload(self) -> None:
        ch_a = self._create_channel(self.hong_token, "sio-iso-a", "PUBLIC", member_ids=[2])
        ch_b = self._create_channel(self.hong_token, "sio-iso-b", "PRIVATE", member_ids=[1])

        dev_client = _AckSocketIOClient(self.ws_url)
        admin_client = _AckSocketIOClient(self.ws_url)

        try:
            ok1, _ = await dev_client.connect(auth={"token": self.dev_token})
            ok2, _ = await admin_client.connect(auth={"token": self.admin_token})
            self.assertTrue(ok1 and ok2)

            ack_a = await dev_client.emit_with_ack("chat:channel:join", {"channel_id": ch_a["id"]})
            ack_b = await admin_client.emit_with_ack("chat:channel:join", {"channel_id": ch_b["id"]})
            self.assertTrue(ack_a["ok"])
            self.assertTrue(ack_b["ok"])

            status, msg_a = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch_a['id']}/messages",
                token=self.hong_token,
                body={"content": "채널 A 실시간 메시지"},
            )
            self.assertEqual(status, 201)

            await asyncio.sleep(0.4)

            dev_msgs = [p for ev, p in dev_client.events if ev == "chat:message:new"]
            admin_msgs = [p for ev, p in admin_client.events if ev == "chat:message:new"]
            admin_unread = [p for ev, p in admin_client.events if ev == "chat:unread:updated"]

            self.assertEqual(len(dev_msgs), 1)
            self.assertEqual(dev_msgs[0]["id"], msg_a["id"])
            self.assertEqual(dev_msgs[0]["content"], "채널 A 실시간 메시지")
            self.assertEqual(dev_msgs[0]["sender_id"], 3)
            self.assertEqual(dev_msgs[0]["sender_name"], "홍길동")
            self.assertEqual(len(admin_msgs), 0)
            self.assertEqual(len(admin_unread), 0)

            # Admin leaves ch_b room, then Hong sends secret message in PRIVATE ch_b:
            # Admin should NOT get chat:message:new, but SHOULD get minimal chat:unread:updated without content/name
            leave_ack = await admin_client.emit_with_ack(
                "chat:channel:leave", {"channel_id": ch_b["id"]}
            )
            self.assertTrue(leave_ack["ok"])

            status, msg_b = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch_b['id']}/messages",
                token=self.hong_token,
                body={"content": "기밀-본문-절대미노출"},
            )
            self.assertEqual(status, 201)

            await asyncio.sleep(0.4)
            admin_msgs_after = [p for ev, p in admin_client.events if ev == "chat:message:new"]
            admin_unread_after = [p for ev, p in admin_client.events if ev == "chat:unread:updated"]
            dev_unread_b = [
                p
                for ev, p in dev_client.events
                if ev == "chat:unread:updated" and p["channel_id"] == ch_b["id"]
            ]

            self.assertEqual(len(admin_msgs_after), 0)
            self.assertEqual(len(admin_unread_after), 1)
            self.assertEqual(admin_unread_after[0]["channel_id"], ch_b["id"])
            self.assertEqual(admin_unread_after[0]["message_id"], msg_b["id"])
            self.assertNotIn("content", admin_unread_after[0])
            self.assertNotIn("name", admin_unread_after[0])
            self.assertEqual(len(dev_unread_b), 0)
        finally:
            await dev_client.close()
            await admin_client.close()

    async def test_04_kick_evicts_all_sessions_and_db_race_guard_blocks_leak(self) -> None:
        ch = self._create_channel(self.hong_token, "sio-kick-multi", "PRIVATE", member_ids=[2])

        tab1 = _AckSocketIOClient(self.ws_url)
        tab2 = _AckSocketIOClient(self.ws_url)

        try:
            ok1, _ = await tab1.connect(auth={"token": self.dev_token})
            ok2, _ = await tab2.connect(auth={"token": self.dev_token})
            self.assertTrue(ok1 and ok2)

            self.assertTrue(
                (await tab1.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )
            self.assertTrue(
                (await tab2.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # Kick User 2 -> BOTH Socket sessions must be evicted from channel room
            status, res = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/members/2",
                token=self.hong_token,
            )
            self.assertEqual(status, 200)
            self.assertTrue(res["removed"])

            await asyncio.sleep(0.4)

            removed_t1 = [p for ev, p in tab1.events if ev == "chat:channel:removed"]
            removed_t2 = [p for ev, p in tab2.events if ev == "chat:channel:removed"]
            self.assertEqual(len(removed_t1), 1)
            self.assertEqual(len(removed_t2), 1)

            # Send message after kick -> NEITHER tab receives chat:message:new nor chat:unread:updated
            _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": "강퇴 후 기밀 메시지"},
            )
            await asyncio.sleep(0.4)

            self.assertEqual([p for ev, p in tab1.events if ev == "chat:message:new"], [])
            self.assertEqual([p for ev, p in tab2.events if ev == "chat:message:new"], [])
            self.assertEqual([p for ev, p in tab1.events if ev == "chat:unread:updated"], [])
            self.assertEqual([p for ev, p in tab2.events if ev == "chat:unread:updated"], [])

            # Re-invite User 2, join room, then deactivate membership directly in DB (simulating race)
            status, _ = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/members",
                token=self.hong_token,
                body={"user_id": 2},
            )
            self.assertEqual(status, 201)
            self.assertTrue(
                (await tab1.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            with SessionLocal() as db:
                db.execute(
                    sa.text(
                        "UPDATE channel_members SET is_active = FALSE, left_at = NOW() "
                        "WHERE channel_id = :cid AND user_id = 2"
                    ),
                    {"cid": ch["id"]},
                )
                db.commit()

            # Pre-emit room prune must block message delivery even without room removal event
            _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": "DB 직접 권한 회수 후 메시지"},
            )
            await asyncio.sleep(0.4)
            self.assertEqual([p for ev, p in tab1.events if ev == "chat:message:new"], [])
        finally:
            await tab1.close()
            await tab2.close()

    async def test_05_rollback_emits_zero_and_emit_failure_preserves_db_message(self) -> None:
        ch = self._create_channel(self.hong_token, "sio-tx-guard", "PUBLIC", member_ids=[2])
        dev_client = _AckSocketIOClient(self.ws_url)

        try:
            ok, _ = await dev_client.connect(auth={"token": self.dev_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await dev_client.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # 1. Force DB error before commit -> must rollback and emit 0 events
            with patch.object(
                message_repository,
                "add_message",
                side_effect=RuntimeError("simulated DB failure"),
            ), patch.object(
                socketio_server,
                "emit_chat_message_after_commit",
                wraps=socketio_server.emit_chat_message_after_commit,
            ) as spy_emit:
                status, _ = _http_json_raw(
                    self.base_url,
                    "POST",
                    f"/api/channels/{ch['id']}/messages",
                    token=self.hong_token,
                    body={"content": "롤백되어야 하는 메시지"},
                )
                self.assertEqual(status, 500)
                self.assertEqual(spy_emit.call_count, 0)

            await asyncio.sleep(0.3)
            self.assertEqual([p for ev, p in dev_client.events if ev == "chat:message:new"], [])

            # 2. Force Socket emit failure -> HTTP 201 & message persisted in DB!
            async def _failing_emit(*args, **kwargs):
                raise RuntimeError("simulated socket emit error")

            with patch.object(socketio_server, "emit_chat_message", side_effect=_failing_emit):
                status, created = _http_json(
                    self.base_url,
                    "POST",
                    f"/api/channels/{ch['id']}/messages",
                    token=self.hong_token,
                    body={"content": "emit 실패해도 DB에 남아야 하는 메시지"},
                )
                self.assertEqual(status, 201)

            status, page = _http_json(
                self.base_url,
                "GET",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
            )
            self.assertEqual(status, 200)
            saved_ids = [item["id"] for item in page["items"]]
            self.assertIn(created["id"], saved_ids)
        finally:
            await dev_client.close()

    async def test_06_concurrent_message_send_and_kick_race(self) -> None:
        ch = self._create_channel(self.hong_token, "sio-race-send-kick", "PRIVATE", member_ids=[2])
        dev_client = _AckSocketIOClient(self.ws_url)

        try:
            ok, _ = await dev_client.connect(auth={"token": self.dev_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await dev_client.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            def _send_as_dev():
                return _http_json_raw(
                    self.base_url,
                    "POST",
                    f"/api/channels/{ch['id']}/messages",
                    token=self.dev_token,
                    body={"content": "동시성 강퇴 경합 메시지"},
                )

            def _kick_dev():
                return _http_json_raw(
                    self.base_url,
                    "DELETE",
                    f"/api/channels/{ch['id']}/members/2",
                    token=self.hong_token,
                )

            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=2) as pool:
                fut_send = loop.run_in_executor(pool, _send_as_dev)
                fut_kick = loop.run_in_executor(pool, _kick_dev)
                (send_status, _), (kick_status, _) = await asyncio.gather(fut_send, fut_kick)

            self.assertEqual(kick_status, 200)
            self.assertIn(send_status, (201, 403))

            await asyncio.sleep(0.4)
            before_count = len([p for ev, p in dev_client.events if ev == "chat:message:new"])

            # Subsequent message after kick must NEVER reach evicted dev_client
            status, _ = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": "경합 종료 후 비밀 메시지"},
            )
            self.assertEqual(status, 201)
            await asyncio.sleep(0.4)

            after_count = len([p for ev, p in dev_client.events if ev == "chat:message:new"])
            self.assertEqual(after_count, before_count)
        finally:
            await dev_client.close()

    async def test_07_unread_count_and_multi_tab_read_sync_accuracy(self) -> None:
        ch = self._create_channel(self.hong_token, "sio-unread-sync", "PUBLIC", member_ids=[2])

        sent_ids: list[int] = []
        for idx in range(1, 4):
            status, msg = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages",
                token=self.hong_token,
                body={"content": f"미읽음 테스트 {idx}"},
            )
            self.assertEqual(status, 201)
            sent_ids.append(msg["id"])

        # Own messages must NOT count as unread for sender (Hong)
        status, hong_channels = _http_json(
            self.base_url, "GET", "/api/channels?joined_only=true", token=self.hong_token
        )
        self.assertEqual(status, 200)
        hong_ch = next(c for c in hong_channels if c["id"] == ch["id"])
        self.assertEqual(hong_ch["unread_count"], 0)

        # Recipient (Dev) sees unread_count == 3 in both list & detail
        status, dev_channels = _http_json(
            self.base_url, "GET", "/api/channels?joined_only=true", token=self.dev_token
        )
        self.assertEqual(status, 200)
        dev_ch = next(c for c in dev_channels if c["id"] == ch["id"])
        self.assertEqual(dev_ch["unread_count"], 3)

        status, dev_detail = _http_json(
            self.base_url, "GET", f"/api/channels/{ch['id']}", token=self.dev_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(dev_detail["unread_count"], 3)

        # Multi-tab read sync: Dev tab2 listens on user:2 while tab1 updates read position to msg #2
        dev_tab2 = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await dev_tab2.connect(auth={"token": self.dev_token})
            self.assertTrue(ok)

            status, read_res = _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/read",
                token=self.dev_token,
                body={"message_id": sent_ids[1]},
            )
            self.assertEqual(status, 200)
            self.assertTrue(read_res["updated"])
            self.assertEqual(read_res["last_read_message_id"], sent_ids[1])

            await asyncio.sleep(0.4)
            read_events = [p for ev, p in dev_tab2.events if ev == "chat:read:updated"]
            self.assertEqual(len(read_events), 1)
            self.assertEqual(read_events[0]["channel_id"], ch["id"])
            self.assertEqual(read_events[0]["last_read_message_id"], sent_ids[1])

            # Non-regression: older message_id must not move pointer backward
            status, regress_res = _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/read",
                token=self.dev_token,
                body={"message_id": sent_ids[0]},
            )
            self.assertEqual(status, 200)
            self.assertFalse(regress_res["updated"])
            self.assertEqual(regress_res["last_read_message_id"], sent_ids[1])

            status, dev_detail_mid = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}", token=self.dev_token
            )
            self.assertEqual(status, 200)
            self.assertEqual(dev_detail_mid["unread_count"], 1)

            # Advance to latest -> unread_count == 0
            status, final_read = _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/read",
                token=self.dev_token,
                body={"message_id": sent_ids[2]},
            )
            self.assertEqual(status, 200)
            self.assertTrue(final_read["updated"])

            status, dev_detail_end = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}", token=self.dev_token
            )
            self.assertEqual(status, 200)
            self.assertEqual(dev_detail_end["unread_count"], 0)
        finally:
            await dev_tab2.close()


if __name__ == "__main__":
    unittest.main()
