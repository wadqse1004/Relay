import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

import sqlalchemy as sa

from app.core import socketio_server
from app.core.database import SessionLocal
from app.core.presence_store import InMemoryPresenceStore, get_presence_store
from app.core.security import create_access_token, hash_password
from app.services import presence_service
from tests.test_socketio_chat import _AckSocketIOClient, _http_json_raw
from tests.test_socketio_jwt_and_notifications import _TestServer, _http_json


class PresenceStoreAndIntegrationTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        get_presence_store().reset()
        with SessionLocal() as db:
            rows = db.execute(
                sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
            ).all()
            cls.original_last_seen = {int(uid): ts for uid, ts in rows}

        cls.srv = _TestServer()
        cls.srv.start()
        cls.base_url = cls.srv.base_url
        cls.ws_url = cls.srv.ws_url
        cls.admin_token = create_access_token(subject="1")
        cls.dev_token = create_access_token(subject="2")
        cls.hong_token = create_access_token(subject="3")
        cls.created_user_ids: list[int] = []
        cls.created_channel_ids: list[int] = []

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            get_presence_store().reset()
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
                if cls.created_user_ids:
                    db.execute(
                        sa.text("DELETE FROM users WHERE id = ANY(:ids)"),
                        {"ids": cls.created_user_ids},
                    )
                db.commit()
        finally:
            cls.srv.stop()

    async def asyncSetUp(self) -> None:
        get_presence_store().reset()

    def test_01_store_multi_session_idempotency_delayed_disconnect_and_parallel_concurrency(self) -> None:
        store = InMemoryPresenceStore()

        # 1. First session -> OFFLINE to ONLINE
        t1 = store.add_session(2, "sid-1")
        self.assertTrue(t1.changed)
        self.assertEqual(t1.previous_status, "OFFLINE")
        self.assertEqual(t1.current_status, "ONLINE")
        self.assertEqual(t1.session_count, 1)

        # Duplicate add of same sid -> idempotent, changed=False
        t1_dup = store.add_session(2, "sid-1")
        self.assertFalse(t1_dup.changed)
        self.assertEqual(t1_dup.session_count, 1)

        # 2. Second session -> stays ONLINE, no duplicate ONLINE transition
        t2 = store.add_session(2, "sid-2")
        self.assertFalse(t2.changed)
        self.assertEqual(t2.current_status, "ONLINE")
        self.assertEqual(t2.session_count, 2)
        self.assertEqual(store.get_user_sessions(2), {"sid-1", "sid-2"})

        # 3. Close first session -> stays ONLINE
        r1 = store.remove_session(2, "sid-1")
        self.assertFalse(r1.changed)
        self.assertEqual(r1.current_status, "ONLINE")
        self.assertEqual(r1.session_count, 1)

        # Duplicate disconnect of already-removed sid-1 -> no-op, stays ONLINE
        r1_dup = store.remove_session(2, "sid-1")
        self.assertFalse(r1_dup.changed)
        self.assertEqual(r1_dup.current_status, "ONLINE")
        self.assertEqual(r1_dup.session_count, 1)

        # 8. Reconnect sid-3 then stale sid-1 delayed disconnect -> stays ONLINE
        store.add_session(2, "sid-3")
        r_stale = store.remove_session(2, "sid-1")
        self.assertFalse(r_stale.changed)
        self.assertEqual(store.get_user_status(2), "ONLINE")
        self.assertEqual(store.get_session_count(2), 2)

        # 4. Close remaining sessions -> last one transitions to OFFLINE
        r2 = store.remove_session(2, "sid-2")
        self.assertFalse(r2.changed)
        r3 = store.remove_session(2, "sid-3")
        self.assertTrue(r3.changed)
        self.assertEqual(r3.previous_status, "ONLINE")
        self.assertEqual(r3.current_status, "OFFLINE")
        self.assertEqual(r3.session_count, 0)

        # 7. Parallel connect/disconnect concurrency stress test
        def _worker(idx: int) -> None:
            sid = f"parallel-sid-{idx}"
            store.add_session(3, sid)
            store.remove_session(3, sid)

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(_worker, range(60)))

        self.assertEqual(store.get_session_count(3), 0)
        self.assertEqual(store.get_user_status(3), "OFFLINE")

        # 15. Fresh store (server restart simulation) has zero stale ONLINE entries
        store.add_session(2, "before-restart-sid")
        self.assertEqual(store.get_user_status(2), "ONLINE")
        fresh_store = InMemoryPresenceStore()
        self.assertEqual(fresh_store.get_user_status(2), "OFFLINE")
        self.assertEqual(fresh_store.get_online_user_ids(), set())

    async def test_02_socket_connect_multi_session_disconnect_and_last_seen_persistence(self) -> None:
        observer = _AckSocketIOClient(self.ws_url)
        dev_tab1 = _AckSocketIOClient(self.ws_url)
        dev_tab2 = _AckSocketIOClient(self.ws_url)

        try:
            ok, _ = await observer.connect(auth={"token": self.hong_token})
            self.assertTrue(ok)
            await asyncio.sleep(0.15)
            observer.events.clear()

            # Dev tab 1 connects -> observer receives exactly 1 ONLINE event (no PII!)
            ok1, _ = await dev_tab1.connect(auth={"token": self.dev_token})
            self.assertTrue(ok1)
            await asyncio.sleep(0.3)

            dev_events = [
                p
                for ev, p in observer.events
                if ev == "presence:updated" and p.get("user_id") == 2
            ]
            self.assertEqual(len(dev_events), 1)
            self.assertEqual(dev_events[0]["status"], "ONLINE")
            self.assertIsNone(dev_events[0]["last_seen_at"])
            for forbidden in ("email", "password", "token", "sid", "ip"):
                self.assertNotIn(forbidden, dev_events[0])

            # Dev tab 2 connects -> NO duplicate ONLINE event!
            ok2, _ = await dev_tab2.connect(auth={"token": self.dev_token})
            self.assertTrue(ok2)
            await asyncio.sleep(0.3)
            dev_events = [
                p
                for ev, p in observer.events
                if ev == "presence:updated" and p.get("user_id") == 2
            ]
            self.assertEqual(len(dev_events), 1)
            self.assertEqual(get_presence_store().get_session_count(2), 2)

            # REST GET /api/presence shows user 2 & 3 ONLINE
            st, snap = _http_json(
                self.base_url, "GET", "/api/presence?user_ids=1,2,3", token=self.hong_token
            )
            self.assertEqual(st, 200)
            by_id = {item["user_id"]: item for item in snap["items"]}
            self.assertEqual(by_id[1]["status"], "OFFLINE")
            self.assertEqual(by_id[2]["status"], "ONLINE")
            self.assertIsNone(by_id[2]["last_seen_at"])
            self.assertEqual(by_id[3]["status"], "ONLINE")

            # Disconnect tab 1 only -> stays ONLINE, no OFFLINE event
            await dev_tab1.close()
            await asyncio.sleep(0.3)
            dev_events = [
                p
                for ev, p in observer.events
                if ev == "presence:updated" and p.get("user_id") == 2
            ]
            self.assertEqual(len(dev_events), 1)
            self.assertEqual(get_presence_store().get_user_status(2), "ONLINE")

            # Disconnect tab 2 (last session) -> OFFLINE event + UTC last_seen_at persisted in PostgreSQL!
            before_disconnect = datetime.now(timezone.utc) - timedelta(seconds=2)
            await dev_tab2.close()
            await asyncio.sleep(0.4)

            dev_events = [
                p
                for ev, p in observer.events
                if ev == "presence:updated" and p.get("user_id") == 2
            ]
            self.assertEqual(len(dev_events), 2)
            self.assertEqual(dev_events[1]["status"], "OFFLINE")
            self.assertIsNotNone(dev_events[1]["last_seen_at"])
            self.assertTrue(dev_events[1]["last_seen_at"].endswith("Z"))

            parsed_last_seen = datetime.fromisoformat(
                dev_events[1]["last_seen_at"].replace("Z", "+00:00")
            )
            self.assertGreaterEqual(parsed_last_seen, before_disconnect)

            # Simulate server restart (reset in-memory store) -> REST still returns persisted last_seen_at!
            get_presence_store().reset()
            st, single = _http_json(
                self.base_url, "GET", "/api/presence/2", token=self.hong_token
            )
            self.assertEqual(st, 200)
            self.assertEqual(single["status"], "OFFLINE")
            self.assertEqual(single["last_seen_at"], dev_events[1]["last_seen_at"])
        finally:
            await dev_tab1.close()
            await dev_tab2.close()
            await observer.close()

    async def test_03_auth_spoofing_inactive_rest_guards_and_expired_session_cleanup(self) -> None:
        # 11. Unauthenticated REST API blocked (401)
        st, _ = _http_json_raw(self.base_url, "GET", "/api/presence", token="")
        self.assertEqual(st, 401)
        st, _ = _http_json_raw(self.base_url, "GET", "/api/presence/2", token="invalid.jwt.token")
        self.assertEqual(st, 401)

        # Manual status change endpoint MUST NOT exist (405)
        st, _ = _http_json_raw(
            self.base_url,
            "POST",
            "/api/presence",
            token=self.hong_token,
            body={"status": "ONLINE"},
        )
        self.assertEqual(st, 405)

        # 9. Inactive user socket rejected & REST 404
        with SessionLocal() as db:
            uid = db.execute(
                sa.text(
                    "INSERT INTO users (employee_no, email, password_hash, name, department_id, is_active) "
                    "VALUES ('TMPPRES1', 'tmppres1@relay.local', :pw, '비활성프레즌스', 3, FALSE) RETURNING id"
                ),
                {"pw": hash_password("testpass123")},
            ).scalar()
            db.commit()
            inactive_uid = int(uid)
            self.created_user_ids.append(inactive_uid)

        inactive_token = create_access_token(subject=str(inactive_uid))
        ok, _ = await _AckSocketIOClient(self.ws_url).connect(auth={"token": inactive_token})
        self.assertFalse(ok)
        self.assertEqual(get_presence_store().get_user_status(inactive_uid), "OFFLINE")

        st, _ = _http_json_raw(
            self.base_url, "GET", f"/api/presence/{inactive_uid}", token=self.hong_token
        )
        self.assertEqual(st, 404)

        # 12. Spoofed auth.user_id ignored: Hong sends user_id=2 with Hong's JWT -> ONLY user 3 becomes ONLINE!
        spoof_client = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await spoof_client.connect(
                auth={"token": self.hong_token, "user_id": 2}
            )
            self.assertTrue(ok)
            self.assertEqual(get_presence_store().get_user_status(3), "ONLINE")
            self.assertEqual(get_presence_store().get_user_status(2), "OFFLINE")
        finally:
            await spoof_client.close()
            await asyncio.sleep(0.2)

        # 10. Mid-connection JWT expiry cleans up PresenceStore to OFFLINE & updates last_seen_at!
        st, ch = _http_json(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={"name": "pres-exp-ch", "channel_type": "PUBLIC", "member_ids": [2]},
        )
        self.assertEqual(st, 201)
        self.created_channel_ids.append(ch["id"])

        short_dev = create_access_token(subject="2", expires_delta=timedelta(seconds=2))
        exp_client = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await exp_client.connect(auth={"token": short_dev})
            self.assertTrue(ok)
            self.assertEqual(get_presence_store().get_user_status(2), "ONLINE")

            await asyncio.sleep(2.4)
            try:
                await exp_client.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]})
            except ConnectionError:
                pass
            await asyncio.wait_for(exp_client.disconnected.wait(), timeout=3.0)
            await asyncio.sleep(0.3)

            self.assertEqual(get_presence_store().get_user_status(2), "OFFLINE")
            self.assertEqual(get_presence_store().get_session_count(2), 0)
        finally:
            await exp_client.close()

    async def test_04_presence_emit_failure_preserves_socket_and_db_operations(self) -> None:
        # 14. Presence emit failure MUST NOT break Socket connect or DB operations
        async def _boom(*args, **kwargs):
            raise RuntimeError("simulated presence emit error")

        client = _AckSocketIOClient(self.ws_url)
        try:
            with patch.object(socketio_server.sio, "emit", side_effect=_boom):
                ok, _ = await client.connect(auth={"token": self.dev_token})
                self.assertTrue(ok)
                self.assertEqual(get_presence_store().get_user_status(2), "ONLINE")
        finally:
            await client.close()
            await asyncio.sleep(0.2)

        # Also verify delayed disconnect after reconnect cancels OFFLINE emit when already ONLINE
        store = InMemoryPresenceStore()
        store.add_session(2, "old-sid")
        with SessionLocal() as db:
            # Simulate reconnect of new-sid happening right during DB commit inside handle_user_disconnected
            orig_commit = db.commit

            def _commit_with_reconnect():
                orig_commit()
                store.add_session(2, "new-sid")

            with patch.object(db, "commit", side_effect=_commit_with_reconnect):
                payload = presence_service.handle_user_disconnected(
                    db=db, sid="old-sid", user_id=2, store=store
                )
            self.assertIsNone(payload)
            self.assertEqual(store.get_user_status(2), "ONLINE")


if __name__ == "__main__":
    unittest.main()
