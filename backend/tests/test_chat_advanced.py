import asyncio
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

import sqlalchemy as sa

from app.core import socketio_server
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.repositories import message_repository
from tests.test_socketio_chat import _AckSocketIOClient, _http_json_raw
from tests.test_socketio_jwt_and_notifications import _TestServer, _http_json


class ChatAdvancedFeaturesTest(unittest.IsolatedAsyncioTestCase):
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

    async def test_01_edit_message_auth_validation_timestamps_idempotency_and_archived(self) -> None:
        ch = self._create_channel(self.hong_token, "adv-edit-ch", "PRIVATE", member_ids=[2])
        status, msg = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages",
            token=self.dev_token,
            body={"content": "원본 메시지"},
        )
        self.assertEqual(status, 201)
        orig_created_at = msg["created_at"]

        hong_sock = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await hong_sock.connect(auth={"token": self.hong_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await hong_sock.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # Non-author (even channel OWNER Hong) cannot edit Dev's message -> 403
            st, _ = _http_json_raw(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.hong_token,
                body={"content": "타인 수정 시도"},
            )
            self.assertEqual(st, 403)

            # Non-member (Admin) cannot edit -> 403
            st, _ = _http_json_raw(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.admin_token,
                body={"content": "비멤버 수정 시도"},
            )
            self.assertEqual(st, 403)

            # Blank / >4000 chars rejected -> 400
            for bad in ("", "   ", "x" * 4001):
                st, _ = _http_json_raw(
                    self.base_url,
                    "PATCH",
                    f"/api/channels/{ch['id']}/messages/{msg['id']}",
                    token=self.dev_token,
                    body={"content": bad},
                )
                self.assertEqual(st, 400)

            # Author edits own message -> 200, timestamps preserved/updated, socket event emitted
            st, edited = _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.dev_token,
                body={"content": "수정된 메시지 본문"},
            )
            self.assertEqual(st, 200)
            self.assertEqual(edited["content"], "수정된 메시지 본문")
            self.assertTrue(edited["is_edited"])
            self.assertIsNotNone(edited["edited_at"])
            self.assertEqual(edited["created_at"], orig_created_at)

            await asyncio.sleep(0.3)
            edit_events = [p for ev, p in hong_sock.events if ev == "chat:message:updated"]
            self.assertEqual(len(edit_events), 1)
            self.assertEqual(edit_events[0]["id"], msg["id"])
            self.assertEqual(edit_events[0]["content"], "수정된 메시지 본문")
            self.assertTrue(edit_events[0]["is_edited"])

            # Idempotent edit with identical content -> no timestamp bump, 0 new socket events
            prev_edited_at = edited["edited_at"]
            st, same_res = _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.dev_token,
                body={"content": "  수정된 메시지 본문  "},
            )
            self.assertEqual(st, 200)
            self.assertEqual(same_res["edited_at"], prev_edited_at)
            await asyncio.sleep(0.3)
            self.assertEqual(
                len([p for ev, p in hong_sock.events if ev == "chat:message:updated"]),
                1,
            )

            # Archived channel blocks edit -> 400
            with SessionLocal() as db:
                db.execute(
                    sa.text("UPDATE channels SET is_archived = TRUE, archived_at = NOW() WHERE id = :cid"),
                    {"cid": ch["id"]},
                )
                db.commit()
            st, _ = _http_json_raw(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.dev_token,
                body={"content": "보관 채널 수정 시도"},
            )
            self.assertEqual(st, 400)
        finally:
            await hong_sock.close()

    async def test_02_soft_delete_no_content_leak_idempotency_and_unread_consistency(self) -> None:
        ch = self._create_channel(self.hong_token, "adv-del-ch", "PUBLIC", member_ids=[2])
        secret_text = "절대노출금지-삭제예정-시크릿본문"
        status, msg = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages",
            token=self.hong_token,
            body={"content": secret_text},
        )
        self.assertEqual(status, 201)

        # Before delete: Dev has unread_count == 1
        _, dev_ch_before = _http_json(
            self.base_url, "GET", f"/api/channels/{ch['id']}", token=self.dev_token
        )
        self.assertEqual(dev_ch_before["unread_count"], 1)

        # Non-author cannot delete -> 403
        st, _ = _http_json_raw(
            self.base_url,
            "DELETE",
            f"/api/channels/{ch['id']}/messages/{msg['id']}",
            token=self.dev_token,
        )
        self.assertEqual(st, 403)

        dev_sock = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await dev_sock.connect(auth={"token": self.dev_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await dev_sock.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # Author deletes message -> Soft Delete, content masked to ""
            st, deleted = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.hong_token,
            )
            self.assertEqual(st, 200)
            self.assertTrue(deleted["is_deleted"])
            self.assertIsNotNone(deleted["deleted_at"])
            self.assertEqual(deleted["content"], "")
            self.assertEqual(deleted["reactions"], [])

            await asyncio.sleep(0.3)
            del_events = [p for ev, p in dev_sock.events if ev == "chat:message:deleted"]
            sync_events = [p for ev, p in dev_sock.events if ev == "chat:unread:sync"]
            self.assertEqual(len(del_events), 1)
            self.assertNotIn("content", del_events[0])
            self.assertNotIn(secret_text, str(del_events[0]))
            self.assertGreaterEqual(len(sync_events), 1)

            # Hard delete prohibited: DB row still exists with is_deleted = TRUE
            with SessionLocal() as db:
                row = db.execute(
                    sa.text("SELECT is_deleted, deleted_at FROM messages WHERE id = :id"),
                    {"id": msg["id"]},
                ).first()
                self.assertIsNotNone(row)
                self.assertTrue(row[0])
                self.assertIsNotNone(row[1])

            # REST list & ids sync & thread preview NEVER leak original content
            _, list_res = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}/messages", token=self.dev_token
            )
            self.assertEqual(list_res["items"][0]["content"], "")
            self.assertNotIn(secret_text, str(list_res))

            _, sync_res = _http_json(
                self.base_url,
                "GET",
                f"/api/channels/{ch['id']}/messages?ids={msg['id']}",
                token=self.dev_token,
            )
            self.assertEqual(sync_res["items"][0]["content"], "")
            self.assertTrue(sync_res["items"][0]["is_deleted"])

            _, replies_res = _http_json(
                self.base_url,
                "GET",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/replies",
                token=self.dev_token,
            )
            self.assertEqual(replies_res["parent_message"]["content"], "")

            # Unread count drops to 0 because deleted message is excluded
            _, dev_ch_after = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}", token=self.dev_token
            )
            self.assertEqual(dev_ch_after["unread_count"], 0)

            # Repeat DELETE is idempotent: same deleted_at, 0 duplicate socket events
            st, deleted_again = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.hong_token,
            )
            self.assertEqual(st, 200)
            self.assertEqual(deleted_again["deleted_at"], deleted["deleted_at"])
            await asyncio.sleep(0.3)
            self.assertEqual(
                len([p for ev, p in dev_sock.events if ev == "chat:message:deleted"]),
                1,
            )

            # Post-delete edit, reply, reaction all blocked (400)
            st, _ = _http_json_raw(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.hong_token,
                body={"content": "삭제 후 수정 시도"},
            )
            self.assertEqual(st, 400)

            st, _ = _http_json_raw(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/replies",
                token=self.dev_token,
                body={"content": "삭제 후 답글 시도"},
            )
            self.assertEqual(st, 400)

            st, _ = _http_json_raw(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.dev_token,
                body={"emoji": "👍"},
            )
            self.assertEqual(st, 400)
        finally:
            await dev_sock.close()

    async def test_03_threads_one_level_separation_reply_count_and_unread_exclusion(self) -> None:
        ch1 = self._create_channel(self.hong_token, "adv-thread-1", "PUBLIC", member_ids=[2])
        ch2 = self._create_channel(self.hong_token, "adv-thread-2", "PUBLIC", member_ids=[2])

        _, parent = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch1['id']}/messages",
            token=self.hong_token,
            body={"content": "스레드 최상위 메시지"},
        )
        # Dev marks parent read -> unread_count == 0
        _http_json(
            self.base_url,
            "PATCH",
            f"/api/channels/{ch1['id']}/read",
            token=self.dev_token,
            body={"message_id": parent["id"]},
        )

        dev_sock = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await dev_sock.connect(auth={"token": self.dev_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await dev_sock.emit_with_ack("chat:channel:join", {"channel_id": ch1["id"]}))["ok"]
            )

            # Create 2 replies
            st, r1 = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}/replies",
                token=self.hong_token,
                body={"content": "첫 번째 답글"},
            )
            self.assertEqual(st, 201)
            self.assertEqual(r1["parent_message_id"], parent["id"])

            st, r2 = _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}/replies",
                token=self.dev_token,
                body={"content": "두 번째 답글"},
            )
            self.assertEqual(st, 201)

            await asyncio.sleep(0.3)
            reply_events = [p for ev, p in dev_sock.events if ev == "chat:thread:reply:new"]
            new_msg_events = [p for ev, p in dev_sock.events if ev == "chat:message:new"]
            unread_events = [p for ev, p in dev_sock.events if ev == "chat:unread:updated"]
            self.assertEqual(len(reply_events), 2)
            self.assertEqual(reply_events[-1]["reply_count"], 2)
            # Replies MUST NOT emit chat:message:new or chat:unread:updated!
            self.assertEqual(len(new_msg_events), 0)
            self.assertEqual(len(unread_events), 0)

            # Nested thread (reply to reply) -> 400
            st, _ = _http_json_raw(
                self.base_url,
                "POST",
                f"/api/channels/{ch1['id']}/messages/{r1['id']}/replies",
                token=self.hong_token,
                body={"content": "중첩 답글 시도"},
            )
            self.assertEqual(st, 400)

            # Cross-channel parent reference -> 400
            st, _ = _http_json_raw(
                self.base_url,
                "POST",
                f"/api/channels/{ch2['id']}/messages/{parent['id']}/replies",
                token=self.hong_token,
                body={"content": "타 채널 부모 답글"},
            )
            self.assertEqual(st, 400)

            # Main channel messages exclude replies and report reply_count == 2
            _, main_list = _http_json(
                self.base_url, "GET", f"/api/channels/{ch1['id']}/messages", token=self.dev_token
            )
            self.assertEqual(len(main_list["items"]), 1)
            self.assertEqual(main_list["items"][0]["id"], parent["id"])
            self.assertEqual(main_list["items"][0]["reply_count"], 2)

            # Thread replies do NOT affect channel unread_count & cannot be used as channel read pointer
            _, dev_ch = _http_json(
                self.base_url, "GET", f"/api/channels/{ch1['id']}", token=self.dev_token
            )
            self.assertEqual(dev_ch["unread_count"], 0)

            st, _ = _http_json_raw(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch1['id']}/read",
                token=self.dev_token,
                body={"message_id": r1["id"]},
            )
            self.assertEqual(st, 400)

            # Thread pagination (limit=1)
            _, p1 = _http_json(
                self.base_url,
                "GET",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}/replies?limit=1",
                token=self.dev_token,
            )
            self.assertTrue(p1["has_more"])
            self.assertEqual(len(p1["items"]), 1)
            self.assertEqual(p1["items"][0]["id"], r2["id"])

            _, p2 = _http_json(
                self.base_url,
                "GET",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}/replies?limit=1&before_id={p1['next_cursor']}",
                token=self.dev_token,
            )
            self.assertFalse(p2["has_more"])
            self.assertEqual(p2["items"][0]["id"], r1["id"])

            # Edit & Soft-delete a reply -> reply_count decrements from 2 to 1
            st, r2_edited = _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch1['id']}/messages/{r2['id']}",
                token=self.dev_token,
                body={"content": "수정된 두 번째 답글"},
            )
            self.assertEqual(st, 200)
            self.assertTrue(r2_edited["is_edited"])

            st, r2_deleted = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch1['id']}/messages/{r2['id']}",
                token=self.dev_token,
            )
            self.assertEqual(st, 200)
            self.assertTrue(r2_deleted["is_deleted"])

            _, main_after_reply_del = _http_json(
                self.base_url, "GET", f"/api/channels/{ch1['id']}/messages", token=self.dev_token
            )
            self.assertEqual(main_after_reply_del["items"][0]["reply_count"], 1)

            # Delete parent message -> existing replies STILL readable, new reply blocked
            st, _ = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}",
                token=self.hong_token,
            )
            self.assertEqual(st, 200)

            _, existing_replies = _http_json(
                self.base_url,
                "GET",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}/replies",
                token=self.dev_token,
            )
            self.assertTrue(existing_replies["parent_message"]["is_deleted"])
            self.assertEqual(existing_replies["parent_message"]["content"], "")
            self.assertEqual(existing_replies["parent_message"]["reply_count"], 1)
            self.assertEqual(len(existing_replies["items"]), 2)

            st, _ = _http_json_raw(
                self.base_url,
                "POST",
                f"/api/channels/{ch1['id']}/messages/{parent['id']}/replies",
                token=self.dev_token,
                body={"content": "삭제된 부모에 새 답글"},
            )
            self.assertEqual(st, 400)
        finally:
            await dev_sock.close()

    async def test_04_reactions_idempotency_viewer_flag_user_neutral_socket_and_concurrency(self) -> None:
        ch = self._create_channel(self.hong_token, "adv-react-ch", "PUBLIC", member_ids=[1, 2])
        _, msg = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages",
            token=self.hong_token,
            body={"content": "리액션 테스트 메시지"},
        )
        _, reply = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages/{msg['id']}/replies",
            token=self.dev_token,
            body={"content": "리액션 테스트 답글"},
        )

        # Invalid emoji rejected
        for bad in ("", "   ", "bad emoji", "x" * 51):
            st, _ = _http_json_raw(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.dev_token,
                body={"emoji": bad},
            )
            self.assertEqual(st, 400)

        admin_sock = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await admin_sock.connect(auth={"token": self.admin_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await admin_sock.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # Dev adds 👍 -> reacted_by_me=True, count=1; repeat PUT is idempotent (0 duplicate socket events)
            st, r1 = _http_json(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.dev_token,
                body={"emoji": "👍"},
            )
            self.assertEqual(st, 200)
            self.assertTrue(r1["reacted_by_me"])
            self.assertEqual(r1["reactions"], [{"emoji": "👍", "count": 1, "reacted_by_me": True}])

            st, r1_dup = _http_json(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.dev_token,
                body={"emoji": "👍"},
            )
            self.assertEqual(st, 200)
            self.assertEqual(r1_dup["reactions"][0]["count"], 1)

            await asyncio.sleep(0.3)
            react_events = [p for ev, p in admin_sock.events if ev == "chat:reaction:updated"]
            self.assertEqual(len(react_events), 1)
            # Socket payload MUST be user-neutral (no reacted_by_me key anywhere!)
            self.assertNotIn("reacted_by_me", str(react_events[0]))
            self.assertEqual(react_events[0]["reactions"], [{"emoji": "👍", "count": 1}])

            # Hong also adds 👍 -> count=2; viewer-specific reacted_by_me verified for Hong(True) vs Admin(False)
            _http_json(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.hong_token,
                body={"emoji": "👍"},
            )
            _, hong_msgs = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}/messages", token=self.hong_token
            )
            _, admin_msgs = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}/messages", token=self.admin_token
            )
            self.assertEqual(
                hong_msgs["items"][0]["reactions"],
                [{"emoji": "👍", "count": 2, "reacted_by_me": True}],
            )
            self.assertEqual(
                admin_msgs["items"][0]["reactions"],
                [{"emoji": "👍", "count": 2, "reacted_by_me": False}],
            )

            # Reactions work on thread replies too
            st, reply_react = _http_json(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{reply['id']}/reactions",
                token=self.hong_token,
                body={"emoji": "🎉"},
            )
            self.assertEqual(st, 200)
            self.assertEqual(reply_react["parent_message_id"], msg["id"])

            # Remove reaction & repeat DELETE idempotently
            st, rem = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.dev_token,
                body={"emoji": "👍"},
            )
            self.assertEqual(st, 200)
            self.assertFalse(rem["reacted_by_me"])
            self.assertEqual(rem["reactions"][0]["count"], 1)

            st, rem_dup = _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.dev_token,
                body={"emoji": "👍"},
            )
            self.assertEqual(st, 200)
            self.assertEqual(rem_dup["reactions"][0]["count"], 1)

            # Parallel duplicate reaction requests -> 1 row in DB, all 200
            def _parallel_react(_):
                return _http_json_raw(
                    self.base_url,
                    "PUT",
                    f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                    token=self.admin_token,
                    body={"emoji": "❤️"},
                )

            loop = asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = await asyncio.gather(
                    *[loop.run_in_executor(pool, _parallel_react, i) for i in range(6)]
                )
            self.assertTrue(all(st_code == 200 for st_code, _ in results))

            with SessionLocal() as db:
                cnt = db.execute(
                    sa.text(
                        "SELECT count(*) FROM message_reactions "
                        "WHERE message_id = :mid AND user_id = 1 AND emoji = '❤️' AND is_active = TRUE"
                    ),
                    {"mid": msg["id"]},
                ).scalar()
                self.assertEqual(cnt, 1)
        finally:
            await admin_sock.close()

    async def test_05_concurrency_edit_vs_delete_and_reaction_vs_delete(self) -> None:
        ch = self._create_channel(self.hong_token, "adv-race-ch", "PUBLIC", member_ids=[2])
        _, msg1 = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages",
            token=self.hong_token,
            body={"content": "수정-삭제 경합 대상"},
        )
        _, msg2 = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages",
            token=self.hong_token,
            body={"content": "리액션-삭제 경합 대상"},
        )

        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_edit = loop.run_in_executor(
                pool,
                _http_json_raw,
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg1['id']}",
                self.hong_token,
                {"content": "동시 수정 본문"},
            )
            f_del1 = loop.run_in_executor(
                pool,
                _http_json_raw,
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg1['id']}",
                self.hong_token,
                None,
            )
            (edit_st, _), (del1_st, _) = await asyncio.gather(f_edit, f_del1)

        self.assertEqual(del1_st, 200)
        self.assertIn(edit_st, (200, 400))

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_react = loop.run_in_executor(
                pool,
                _http_json_raw,
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg2['id']}/reactions",
                self.dev_token,
                {"emoji": "✅"},
            )
            f_del2 = loop.run_in_executor(
                pool,
                _http_json_raw,
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg2['id']}",
                self.hong_token,
                None,
            )
            (react_st, _), (del2_st, _) = await asyncio.gather(f_react, f_del2)

        self.assertEqual(del2_st, 200)
        self.assertIn(react_st, (200, 400))

        # Final REST view: both deleted, content masked, reactions empty
        _, final_msgs = _http_json(
            self.base_url, "GET", f"/api/channels/{ch['id']}/messages", token=self.dev_token
        )
        for item in final_msgs["items"]:
            self.assertTrue(item["is_deleted"])
            self.assertEqual(item["content"], "")
            self.assertEqual(item["reactions"], [])

    async def test_06_rollback_emit_failure_and_kicked_user_event_isolation(self) -> None:
        ch = self._create_channel(self.hong_token, "adv-sec-ch", "PRIVATE", member_ids=[2])
        _, msg = _http_json(
            self.base_url,
            "POST",
            f"/api/channels/{ch['id']}/messages",
            token=self.hong_token,
            body={"content": "보안 및 롤백 테스트"},
        )

        dev_sock = _AckSocketIOClient(self.ws_url)
        try:
            ok, _ = await dev_sock.connect(auth={"token": self.dev_token})
            self.assertTrue(ok)
            self.assertTrue(
                (await dev_sock.emit_with_ack("chat:channel:join", {"channel_id": ch["id"]}))["ok"]
            )

            # 1. Forced DB error on reaction -> rollback & 0 socket emits
            with patch.object(
                message_repository,
                "upsert_active_reaction",
                side_effect=RuntimeError("db failure"),
            ):
                st, _ = _http_json_raw(
                    self.base_url,
                    "PUT",
                    f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                    token=self.hong_token,
                    body={"emoji": "👀"},
                )
                self.assertEqual(st, 500)

            await asyncio.sleep(0.3)
            self.assertEqual(
                [p for ev, p in dev_sock.events if ev == "chat:reaction:updated"], []
            )

            # 2. Forced Socket emit failure on edit -> DB edit STILL committed & HTTP 200
            async def _boom(*args, **kwargs):
                raise RuntimeError("socket emit failure")

            with patch.object(socketio_server, "emit_chat_message_updated", side_effect=_boom):
                st, edited = _http_json(
                    self.base_url,
                    "PATCH",
                    f"/api/channels/{ch['id']}/messages/{msg['id']}",
                    token=self.hong_token,
                    body={"content": "emit 실패해도 DB 유지"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(edited["content"], "emit 실패해도 DB 유지")

            _, verify_msgs = _http_json(
                self.base_url, "GET", f"/api/channels/{ch['id']}/messages", token=self.hong_token
            )
            self.assertEqual(verify_msgs["items"][0]["content"], "emit 실패해도 DB 유지")

            # 3. Kick Dev -> Dev receives ZERO subsequent edit/reply/reaction/delete events!
            _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/members/2",
                token=self.hong_token,
            )
            await asyncio.sleep(0.3)
            dev_sock.events.clear()

            _http_json(
                self.base_url,
                "PATCH",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.hong_token,
                body={"content": "강퇴 후 수정 기밀"},
            )
            _http_json(
                self.base_url,
                "POST",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/replies",
                token=self.hong_token,
                body={"content": "강퇴 후 답글 기밀"},
            )
            _http_json(
                self.base_url,
                "PUT",
                f"/api/channels/{ch['id']}/messages/{msg['id']}/reactions",
                token=self.hong_token,
                body={"emoji": "🎉"},
            )
            _http_json(
                self.base_url,
                "DELETE",
                f"/api/channels/{ch['id']}/messages/{msg['id']}",
                token=self.hong_token,
            )
            await asyncio.sleep(0.4)

            leaked = [
                ev
                for ev, _ in dev_sock.events
                if ev
                in (
                    "chat:message:updated",
                    "chat:message:deleted",
                    "chat:thread:reply:new",
                    "chat:reaction:updated",
                )
            ]
            self.assertEqual(leaked, [])
        finally:
            await dev_sock.close()


if __name__ == "__main__":
    unittest.main()
