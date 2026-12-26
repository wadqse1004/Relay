from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
import sqlalchemy as sa

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.presence_store import PresenceStoreUnavailableError
from app.core.redis_presence_store import RedisPresenceStore
from app.repositories import presence_repository
from app.services import presence_service


class RedisPresenceStoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.redis_url = settings.redis_url
        cls.prefix = f"relay_test_rp_{os.getpid()}_{int(time.time())}"
        cls.store = RedisPresenceStore(
            redis_url=cls.redis_url,
            key_prefix=cls.prefix,
            session_ttl_seconds=20,
            instance_id="test-node-1",
            connect_timeout=2.0,
            socket_timeout=2.0,
        )
        if not cls.store.ping():
            raise RuntimeError(
                f"Redis is not reachable at {cls.redis_url}. Start Relay-Redis first."
            )

        with SessionLocal() as db:
            rows = db.execute(
                sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
            ).all()
            cls.original_last_seen = {int(uid): ts for uid, ts in rows}

    @classmethod
    def tearDownClass(cls) -> None:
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
            db.commit()

    def setUp(self) -> None:
        self.store.reset()

    def test_01_redis_store_protocol_data_structures_and_multi_instance_sessions(self) -> None:
        # 1. First session on node-a -> ONLINE, changed=True, rev=1
        t1 = self.store.add_session(2, "sid-a1", instance_id="node-a")
        self.assertTrue(t1.changed)
        self.assertEqual(t1.current_status, "ONLINE")
        self.assertEqual(t1.session_count, 1)
        self.assertEqual(t1.revision, 1)

        # Inspect actual Redis keys & data types
        r = self.store.client
        self.assertEqual(r.type(f"{self.prefix}:presence:session:sid-a1"), "hash")
        self.assertEqual(r.type(f"{self.prefix}:presence:user:2:sessions"), "set")
        self.assertEqual(r.type(f"{self.prefix}:presence:online"), "set")
        self.assertEqual(r.type(f"{self.prefix}:presence:instance:node-a"), "set")
        self.assertEqual(r.type(f"{self.prefix}:presence:expiry"), "zset")
        self.assertEqual(r.hget(f"{self.prefix}:presence:session:sid-a1", "instance_id"), "node-a")

        # 2. Second session on node-b -> stays ONLINE, changed=False (no duplicate ONLINE!)
        t2 = self.store.add_session(2, "sid-b1", instance_id="node-b")
        self.assertFalse(t2.changed)
        self.assertEqual(t2.current_status, "ONLINE")
        self.assertEqual(t2.session_count, 2)
        self.assertEqual(self.store.get_online_user_ids(), {2})
        self.assertEqual(self.store.get_user_sessions(2), {"sid-a1", "sid-b1"})

        # Wrong instance_id cannot remove node-b's session
        r_wrong = self.store.remove_session(2, "sid-b1", instance_id="node-a")
        self.assertFalse(r_wrong.changed)
        self.assertEqual(self.store.get_session_count(2), 2)

        # Remove node-a session -> stays ONLINE (node-b still active)
        r1 = self.store.remove_session(2, "sid-a1", instance_id="node-a")
        self.assertFalse(r1.changed)
        self.assertEqual(r1.current_status, "ONLINE")
        self.assertEqual(r1.session_count, 1)

        # Duplicate / delayed disconnect of sid-a1 -> idempotent, node-b untouched
        r1_dup = self.store.remove_session(2, "sid-a1", instance_id="node-a")
        self.assertFalse(r1_dup.changed)
        self.assertEqual(r1_dup.current_status, "ONLINE")
        self.assertEqual(self.store.get_session_count(2), 1)

        # Remove last session sid-b1 -> OFFLINE, rev increments to 2
        r2 = self.store.remove_session(2, "sid-b1", instance_id="node-b")
        self.assertTrue(r2.changed)
        self.assertEqual(r2.current_status, "OFFLINE")
        self.assertEqual(r2.session_count, 0)
        self.assertEqual(r2.revision, 2)
        self.assertEqual(self.store.get_online_user_ids(), set())

    def test_02_parallel_atomic_connect_disconnect_and_sweep_competition(self) -> None:
        # 12 parallel add_session calls across 2 nodes -> EXACTLY ONE ONLINE transition!
        def _add(i: int):
            inst = "node-a" if i % 2 == 0 else "node-b"
            return self.store.add_session(3, f"par-sid-{i}", instance_id=inst)

        with ThreadPoolExecutor(max_workers=12) as pool:
            add_results = list(pool.map(_add, range(12)))

        online_changes = [r for r in add_results if r.changed]
        self.assertEqual(len(online_changes), 1)
        self.assertEqual(self.store.get_session_count(3), 12)

        # 12 parallel remove_session calls -> EXACTLY ONE OFFLINE transition!
        def _rem(i: int):
            inst = "node-a" if i % 2 == 0 else "node-b"
            return self.store.remove_session(3, f"par-sid-{i}", instance_id=inst)

        with ThreadPoolExecutor(max_workers=12) as pool:
            rem_results = list(pool.map(_rem, range(12)))

        offline_changes = [r for r in rem_results if r.changed]
        self.assertEqual(len(offline_changes), 1)
        self.assertEqual(self.store.get_user_status(3), "OFFLINE")

        # Short-TTL orphan expiry + 6 concurrent sweepers -> EXACTLY ONE OFFLINE transition!
        short_store = RedisPresenceStore(
            redis_url=self.redis_url,
            key_prefix=self.prefix,
            session_ttl_seconds=1,
            instance_id="node-crash",
        )
        short_store.add_session(2, "orphan-1", instance_id="node-crash")
        short_store.add_session(2, "orphan-2", instance_id="node-crash")
        self.assertEqual(short_store.get_user_status(2), "ONLINE")

        time.sleep(1.3)
        # Self-healing read immediately sees user 2 as OFFLINE even before sweeper runs
        self.assertEqual(short_store.get_user_status(2), "OFFLINE")

        with ThreadPoolExecutor(max_workers=6) as pool:
            sweep_results = list(pool.map(lambda _: short_store.sweep_expired(), range(6)))

        all_expired = [item for batch in sweep_results for item in batch]
        self.assertEqual(len(all_expired), 1)
        self.assertEqual(all_expired[0].user_id, 2)
        # User set & expiry zset completely cleaned (no leftover stale SIDs!)
        self.assertEqual(
            short_store.client.scard(f"{self.prefix}:presence:user:2:sessions"), 0
        )
        self.assertEqual(
            short_store.client.zcard(f"{self.prefix}:presence:expiry"), 0
        )

    def test_03_ttl_renewal_and_redis_wipe_session_reregistration(self) -> None:
        short_store = RedisPresenceStore(
            redis_url=self.redis_url,
            key_prefix=self.prefix,
            session_ttl_seconds=2,
            instance_id="node-alive",
        )
        short_store.add_session(2, "alive-sid", instance_id="node-alive")
        short_store.add_session(3, "dead-sid", instance_id="node-dead")

        # Wait 1.2s, renew ONLY alive-sid, wait another 1.2s (total 2.4s > 2s TTL)
        time.sleep(1.2)
        res = short_store.renew_session("alive-sid", 2, "node-alive")
        self.assertIsNone(res)  # Already ONLINE -> no duplicate transition

        time.sleep(1.2)
        expired = short_store.sweep_expired()
        self.assertEqual([e.user_id for e in expired], [3])
        self.assertEqual(short_store.get_user_status(2), "ONLINE")
        self.assertEqual(short_store.get_user_status(3), "OFFLINE")

        # Simulate Redis restart / data loss -> renew_session re-registers alive-sid and emits ONLINE!
        short_store.reset()
        self.assertEqual(short_store.get_user_status(2), "OFFLINE")
        recovered = short_store.renew_session("alive-sid", 2, "node-alive")
        self.assertIsNotNone(recovered)
        self.assertTrue(recovered.changed)
        self.assertEqual(recovered.current_status, "ONLINE")
        self.assertEqual(short_store.get_user_status(2), "ONLINE")

    def test_04_last_seen_monotonic_update_and_db_failure_resilience(self) -> None:
        newer = datetime(2026, 12, 27, 10, 0, 0)
        older = datetime(2026, 12, 27, 9, 0, 0)

        with SessionLocal() as db:
            db.execute(sa.text("UPDATE users SET last_seen_at = NULL WHERE id = 2"))
            db.commit()

            updated_new = presence_repository.update_user_last_seen(db, 2, newer)
            db.commit()
            self.assertTrue(updated_new)

            # Delayed older timestamp MUST NOT regress last_seen_at!
            updated_old = presence_repository.update_user_last_seen(db, 2, older)
            db.commit()
            self.assertFalse(updated_old)

            stored = db.execute(
                sa.text("SELECT last_seen_at FROM users WHERE id = 2")
            ).scalar()
            self.assertEqual(stored, newer)

        # DB failure during disconnect retries cleanly without raising unhandled exception
        self.store.add_session(2, "db-fail-sid", instance_id="node-a")
        with SessionLocal() as db, patch.object(
            presence_repository,
            "update_user_last_seen",
            side_effect=RuntimeError("simulated db timeout"),
        ) as mock_upd:
            payload = presence_service.handle_user_disconnected(
                db=db, sid="db-fail-sid", user_id=2, store=self.store
            )
            self.assertIsNotNone(payload)
            self.assertEqual(payload["status"], "OFFLINE")
            self.assertEqual(mock_upd.call_count, 2)  # Retried once

    def test_05_redis_outage_raises_unavailable_without_inmemory_fallback(self) -> None:
        bad_store = RedisPresenceStore(
            redis_url="redis://127.0.0.1:16399/0",
            key_prefix=self.prefix,
            session_ttl_seconds=10,
            instance_id="node-outage",
            connect_timeout=0.3,
            socket_timeout=0.3,
        )
        self.assertFalse(bad_store.ping())
        with self.assertRaises(PresenceStoreUnavailableError):
            bad_store.add_session(2, "sid-fail")
        with self.assertRaises(PresenceStoreUnavailableError):
            bad_store.get_online_user_ids()

        with SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                presence_service.get_presence_snapshot(db, store=bad_store)
            self.assertEqual(ctx.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
