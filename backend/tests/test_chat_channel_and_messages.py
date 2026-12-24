from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import socket
import threading
import time
import unittest
import urllib.error
import urllib.request

from fastapi import HTTPException
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
import uvicorn

from app.core.database import Base, SessionLocal, engine
from app.core.security import create_access_token, hash_password
from app.main import app as asgi_app
from app.schemas.channel import ChannelMemberAddRequest, ChannelReadUpdateRequest
from app.schemas.message import MessageCreate
from app.services import channel_service, message_service


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _TestServer:
    def __init__(self):
        self.port = _find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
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
        raise RuntimeError("Chat test server did not start in time")

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=5)


def _http_request(
    base_url: str,
    method: str,
    path: str,
    token: str | None = None,
    body: dict | None = None,
) -> tuple[int, object]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"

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
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else None
        except Exception:
            parsed = raw
        return err.code, parsed


class ChatChannelAndMessageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _TestServer()
        cls.srv.start()
        cls.base_url = cls.srv.base_url

        # Seed users: 1=시스템관리자, 2=김개발, 3=홍길동
        cls.admin_token = create_access_token(subject="1")
        cls.dev_token = create_access_token(subject="2")
        cls.hong_token = create_access_token(subject="3")

        cls.created_channel_ids: list[int] = []
        cls.created_user_ids: list[int] = []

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
                        sa.text(
                            "UPDATE messages SET parent_message_id = NULL "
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

    def _create_temp_user(self, suffix: str, is_active: bool = True) -> int:
        with SessionLocal() as db:
            uid = int(
                db.execute(
                    sa.text(
                        "INSERT INTO users (employee_no, email, password_hash, name, department_id, is_active) "
                        "VALUES (:emp, :email, :pw, :name, 3, :active) RETURNING id"
                    ),
                    {
                        "emp": f"CHT{suffix}",
                        "email": f"cht_{suffix.lower()}@relay.local",
                        "pw": hash_password("testpass123"),
                        "name": f"채팅테스트{suffix}",
                        "active": is_active,
                    },
                ).scalar()
            )
            db.commit()
            self.created_user_ids.append(uid)
            return uid

    def test_01_db_and_orm_metadata_parity_and_common_codes(self) -> None:
        inspector = sa.inspect(engine)
        chat_tables = ["channels", "channel_members", "messages", "message_reactions"]

        for table_name in chat_tables:
            self.assertIn(table_name, Base.metadata.tables)
            orm_table = Base.metadata.tables[table_name]
            db_cols = {col["name"]: col for col in inspector.get_columns(table_name)}
            orm_cols = {col.name: col for col in orm_table.columns}

            self.assertEqual(
                set(orm_cols.keys()),
                set(db_cols.keys()),
                f"Column mismatch on table {table_name}",
            )
            for col_name, orm_col in orm_cols.items():
                self.assertEqual(
                    bool(orm_col.nullable),
                    bool(db_cols[col_name]["nullable"]),
                    f"Nullability mismatch on {table_name}.{col_name}",
                )

        # Verify common codes exist
        with SessionLocal() as db:
            rows = db.execute(
                sa.text(
                    "SELECT cg.code, cc.code FROM common_codes cc "
                    "JOIN code_groups cg ON cg.id = cc.group_id "
                    "WHERE cg.code IN ('CHANNEL_TYPE','CHANNEL_ROLE','MESSAGE_TYPE') "
                    "AND cc.is_active = TRUE"
                )
            ).all()
            pairs = {(g, c) for g, c in rows}
            for expected in [
                ("CHANNEL_TYPE", "PUBLIC"),
                ("CHANNEL_TYPE", "PRIVATE"),
                ("CHANNEL_TYPE", "DIRECT"),
                ("CHANNEL_ROLE", "OWNER"),
                ("CHANNEL_ROLE", "ADMIN"),
                ("CHANNEL_ROLE", "MEMBER"),
                ("MESSAGE_TYPE", "TEXT"),
                ("MESSAGE_TYPE", "SYSTEM"),
            ]:
                self.assertIn(expected, pairs)

    def test_02_channel_creation_rollback_and_spoofing_blocked(self) -> None:
        # Unauthenticated requests -> 401
        status, _ = _http_request(self.base_url, "GET", "/api/channels")
        self.assertEqual(status, 401)

        # creator_id spoofing -> 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={"name": "위조채널", "channel_type": "PUBLIC", "creator_id": 2},
        )
        self.assertEqual(status, 403)

        # DIRECT type blocked in Day 22 -> 400
        status, _ = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={"name": "DM채널", "channel_type": "DIRECT"},
        )
        self.assertEqual(status, 400)

        # Create failure with invalid member rolls back entire channel creation
        rollback_name = "ROLLBACK-TEST-CHANNEL-999"
        status, _ = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={
                "name": rollback_name,
                "channel_type": "PUBLIC",
                "member_ids": [999999],
            },
        )
        self.assertEqual(status, 400)

        with SessionLocal() as db:
            cnt = db.execute(
                sa.text("SELECT count(*) FROM channels WHERE name = :n"),
                {"n": rollback_name},
            ).scalar()
            self.assertEqual(cnt, 0)

        # Successful PUBLIC channel creation -> creator automatically registered as OWNER
        status, ch = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={
                "name": "공지-테스트",
                "description": "Day 22 공개 채널",
                "channel_type": "PUBLIC",
            },
        )
        self.assertEqual(status, 201)
        self.created_channel_ids.append(int(ch["id"]))
        self.assertEqual(ch["channel_type"], "PUBLIC")
        self.assertEqual(ch["member_count"], 1)
        self.assertTrue(ch["is_member"])
        self.assertEqual(ch["my_role"], "OWNER")

    def test_03_public_private_visibility_permissions_rejoin_and_last_manager(self) -> None:
        inactive_uid = self._create_temp_user("INACT1", is_active=False)

        # 1. Create PUBLIC channel as 김개발(2)
        status, pub = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.dev_token,
            body={"name": "개발팀-공개", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        pub_id = int(pub["id"])
        self.created_channel_ids.append(pub_id)

        # 2. Create PRIVATE channel as 시스템관리자(1)
        status, priv = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.admin_token,
            body={"name": "임원-비공개", "channel_type": "PRIVATE"},
        )
        self.assertEqual(status, 201)
        priv_id = int(priv["id"])
        self.created_channel_ids.append(priv_id)

        # Non-member 홍길동(3): sees PUBLIC channel, NEVER sees PRIVATE channel
        status, hong_channels = _http_request(
            self.base_url, "GET", "/api/channels", token=self.hong_token
        )
        self.assertEqual(status, 200)
        hong_ch_ids = [c["id"] for c in hong_channels]
        self.assertIn(pub_id, hong_ch_ids)
        self.assertNotIn(priv_id, hong_ch_ids)

        # Non-member accessing PRIVATE channel detail / members / self-join / messages -> 403
        for method, path, body in [
            ("GET", f"/api/channels/{priv_id}", None),
            ("GET", f"/api/channels/{priv_id}/members", None),
            ("POST", f"/api/channels/{priv_id}/members", {}),
            ("GET", f"/api/channels/{priv_id}/messages", None),
            ("POST", f"/api/channels/{priv_id}/messages", {"content": "무단 접근"}),
        ]:
            status, _ = _http_request(
                self.base_url, method, path, token=self.hong_token, body=body
            )
            self.assertEqual(status, 403, f"Expected 403 for {method} {path}")

        # Non-member on PUBLIC channel: can view detail/members, CANNOT read/write messages before joining
        status, pub_detail = _http_request(
            self.base_url, "GET", f"/api/channels/{pub_id}", token=self.hong_token
        )
        self.assertEqual(status, 200)
        self.assertFalse(pub_detail["is_member"])

        status, _ = _http_request(
            self.base_url, "GET", f"/api/channels/{pub_id}/messages", token=self.hong_token
        )
        self.assertEqual(status, 403)

        # Self-join PUBLIC with ADMIN role -> 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.hong_token,
            body={"role": "ADMIN"},
        )
        self.assertEqual(status, 403)

        # Self-join PUBLIC as MEMBER -> 201
        status, joined = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.hong_token,
            body={},
        )
        self.assertEqual(status, 201)
        self.assertEqual(joined["user_id"], 3)
        self.assertEqual(joined["role"], "MEMBER")

        # Duplicate join -> 409
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.hong_token,
            body={},
        )
        self.assertEqual(status, 409)

        # Regular MEMBER cannot invite or kick another user -> 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.hong_token,
            body={"user_id": 1},
        )
        self.assertEqual(status, 403)

        status, _ = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{pub_id}/members/2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        # Inviting inactive user -> 400
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.dev_token,
            body={"user_id": inactive_uid},
        )
        self.assertEqual(status, 400)

        # Sole OWNER(2) cannot leave while MEMBER(3) remains -> 400
        status, _ = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{pub_id}/members/2",
            token=self.dev_token,
        )
        self.assertEqual(status, 400)

        # OWNER(2) invites ADMIN(1); ADMIN cannot kick OWNER -> 403
        status, admin_m = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.dev_token,
            body={"user_id": 1, "role": "ADMIN"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(admin_m["role"], "ADMIN")

        status, _ = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{pub_id}/members/2",
            token=self.admin_token,
        )
        self.assertEqual(status, 403)

        # MEMBER(3) leaves freely -> 200, then re-joins -> 201 (row reactivated)
        status, removed = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{pub_id}/members/3",
            token=self.hong_token,
        )
        self.assertEqual(status, 200)
        self.assertTrue(removed["removed"])

        status, rejoined = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{pub_id}/members",
            token=self.hong_token,
            body={},
        )
        self.assertEqual(status, 201)
        self.assertEqual(rejoined["user_id"], 3)

        # Now OWNER(2) CAN leave because ADMIN(1) remains -> 200
        status, _ = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{pub_id}/members/2",
            token=self.dev_token,
        )
        self.assertEqual(status, 200)

        # Last 1-person channel (priv_id owned solely by admin 1) -> OWNER CAN leave
        status, _ = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{priv_id}/members/1",
            token=self.admin_token,
        )
        self.assertEqual(status, 200)

    def test_04_parallel_concurrent_join_requests_prevent_duplicates(self) -> None:
        status, ch = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.admin_token,
            body={"name": "동시가입-테스트", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        ch_id = int(ch["id"])
        self.created_channel_ids.append(ch_id)

        workers = 5
        barrier = threading.Barrier(workers)

        def worker(_idx: int) -> tuple[bool, int]:
            with SessionLocal() as db:
                barrier.wait(timeout=5)
                try:
                    channel_service.add_channel_member(
                        db=db,
                        channel_id=ch_id,
                        actor_id=3,
                        request=ChannelMemberAddRequest(),
                    )
                    return True, 201
                except HTTPException as exc:
                    return False, exc.status_code

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(worker, range(workers)))

        successes = [r for r in results if r[0]]
        conflicts = [r for r in results if not r[0] and r[1] == 409]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(conflicts), workers - 1)

        with SessionLocal() as db:
            cnt = db.execute(
                sa.text(
                    "SELECT count(*) FROM channel_members "
                    "WHERE channel_id = :cid AND user_id = 3 AND is_active = TRUE"
                ),
                {"cid": ch_id},
            ).scalar()
            self.assertEqual(cnt, 1)

    def test_05_messages_validation_archived_and_cross_channel_integrity(self) -> None:
        # Two channels with 홍길동(3) as OWNER
        status, ch1 = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={"name": "메시지-채널1", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        ch1_id = int(ch1["id"])
        self.created_channel_ids.append(ch1_id)

        status, ch2 = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.hong_token,
            body={"name": "메시지-채널2", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        ch2_id = int(ch2["id"])
        self.created_channel_ids.append(ch2_id)

        # sender_id spoofing -> 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch1_id}/messages",
            token=self.hong_token,
            body={"content": "위조 메시지", "sender_id": 2},
        )
        self.assertEqual(status, 403)

        # Blank / whitespace content -> 400
        for bad in ("", "   \n\t  "):
            status, _ = _http_request(
                self.base_url,
                "POST",
                f"/api/channels/{ch1_id}/messages",
                token=self.hong_token,
                body={"content": bad},
            )
            self.assertEqual(status, 400)

        # Exceeds 4000 chars -> 400; exactly 4000 chars -> 201
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch1_id}/messages",
            token=self.hong_token,
            body={"content": "a" * 4001},
        )
        self.assertEqual(status, 400)

        status, msg1 = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch1_id}/messages",
            token=self.hong_token,
            body={"content": "a" * 4000},
        )
        self.assertEqual(status, 201)
        self.assertEqual(msg1["sender_id"], 3)
        self.assertEqual(msg1["sender_name"], "홍길동")
        msg1_id = int(msg1["id"])

        # Cross-channel parent_message_id via API -> 400
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch2_id}/messages",
            token=self.hong_token,
            body={"content": "타 채널 부모 참조", "parent_message_id": msg1_id},
        )
        self.assertEqual(status, 400)

        # Cross-channel cursor via API -> 400
        status, _ = _http_request(
            self.base_url,
            "GET",
            f"/api/channels/{ch2_id}/messages?before_id={msg1_id}",
            token=self.hong_token,
        )
        self.assertEqual(status, 400)

        # Direct DB constraint check: cross-channel parent_message_id & last_read_message_id blocked by composite FK
        with SessionLocal() as db:
            text_type_id = db.execute(
                sa.text(
                    "SELECT cc.id FROM common_codes cc "
                    "JOIN code_groups cg ON cg.id = cc.group_id "
                    "WHERE cg.code = 'MESSAGE_TYPE' AND cc.code = 'TEXT'"
                )
            ).scalar()
            with self.assertRaises(IntegrityError):
                db.execute(
                    sa.text(
                        "INSERT INTO messages (channel_id, sender_id, message_type_id, content, parent_message_id) "
                        "VALUES (:cid, 3, :tid, 'cross-channel parent', :pid)"
                    ),
                    {"cid": ch2_id, "tid": text_type_id, "pid": msg1_id},
                )
                db.commit()
            db.rollback()

            with self.assertRaises(IntegrityError):
                db.execute(
                    sa.text(
                        "UPDATE channel_members SET last_read_message_id = :mid "
                        "WHERE channel_id = :cid AND user_id = 3"
                    ),
                    {"mid": msg1_id, "cid": ch2_id},
                )
                db.commit()
            db.rollback()

            # Duplicate message_reactions blocked by UNIQUE (message_id, user_id, emoji)
            db.execute(
                sa.text(
                    "INSERT INTO message_reactions (message_id, user_id, emoji) "
                    "VALUES (:mid, 3, 'thumbs_up')"
                ),
                {"mid": msg1_id},
            )
            db.commit()
            with self.assertRaises(IntegrityError):
                db.execute(
                    sa.text(
                        "INSERT INTO message_reactions (message_id, user_id, emoji) "
                        "VALUES (:mid, 3, 'thumbs_up')"
                    ),
                    {"mid": msg1_id},
                )
                db.commit()
            db.rollback()

        # Archived channel blocks new writes (400) while allowing read (200)
        with SessionLocal() as db:
            db.execute(
                sa.text("UPDATE channels SET is_archived = TRUE, archived_at = NOW() WHERE id = :id"),
                {"id": ch1_id},
            )
            db.commit()

        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch1_id}/messages",
            token=self.hong_token,
            body={"content": "보관 채널 작성 시도"},
        )
        self.assertEqual(status, 400)

        status, read_res = _http_request(
            self.base_url,
            "GET",
            f"/api/channels/{ch1_id}/messages",
            token=self.hong_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(read_res["items"]), 1)

    def test_06_cursor_pagination_same_timestamp_deterministic_no_gap_no_dup(self) -> None:
        status, ch = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.dev_token,
            body={"name": "페이지네이션-테스트", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        ch_id = int(ch["id"])
        self.created_channel_ids.append(ch_id)

        # Insert 15 messages: 5 earlier + 5 with IDENTICAL timestamp + 5 newer
        base_ts = datetime(2026, 12, 24, 15, 0, 0)
        same_ts = datetime(2026, 12, 24, 15, 1, 0)
        inserted_ids: list[int] = []

        with SessionLocal() as db:
            text_type_id = db.execute(
                sa.text(
                    "SELECT cc.id FROM common_codes cc "
                    "JOIN code_groups cg ON cg.id = cc.group_id "
                    "WHERE cg.code = 'MESSAGE_TYPE' AND cc.code = 'TEXT'"
                )
            ).scalar()
            for idx in range(15):
                if idx < 5:
                    ts = datetime(2026, 12, 24, 15, 0, idx)
                elif idx < 10:
                    ts = same_ts  # 5 messages with IDENTICAL created_at!
                else:
                    ts = datetime(2026, 12, 24, 15, 2, idx - 10)
                mid = int(
                    db.execute(
                        sa.text(
                            "INSERT INTO messages "
                            "(channel_id, sender_id, message_type_id, content, created_by, created_at, updated_by, updated_at) "
                            "VALUES (:cid, 2, :tid, :content, 2, :ts, 2, :ts) RETURNING id"
                        ),
                        {
                            "cid": ch_id,
                            "tid": text_type_id,
                            "content": f"msg-{idx + 1}",
                            "ts": ts,
                        },
                    ).scalar()
                )
                inserted_ids.append(mid)
            db.commit()

        # Backward pagination (limit=4) until has_more is False
        collected_backward: list[int] = []
        cursor = None
        pages = 0
        while True:
            pages += 1
            query = f"/api/channels/{ch_id}/messages?limit=4"
            if cursor is not None:
                query += f"&before_id={cursor}"
            status, page = _http_request(self.base_url, "GET", query, token=self.dev_token)
            self.assertEqual(status, 200)
            page_ids = [item["id"] for item in page["items"]]
            # Each page is ordered oldest -> newest
            self.assertEqual(page_ids, sorted(page_ids))
            collected_backward = page_ids + collected_backward
            if not page["has_more"]:
                self.assertIsNone(page["next_cursor"])
                break
            self.assertIsNotNone(page["next_cursor"])
            cursor = page["next_cursor"]

        self.assertEqual(pages, 4)
        self.assertEqual(collected_backward, inserted_ids)

        # Forward recovery pagination (after_id = 3rd message, limit=4)
        collected_forward: list[int] = []
        cursor = inserted_ids[2]
        while True:
            status, page = _http_request(
                self.base_url,
                "GET",
                f"/api/channels/{ch_id}/messages?limit=4&after_id={cursor}",
                token=self.dev_token,
            )
            self.assertEqual(status, 200)
            page_ids = [item["id"] for item in page["items"]]
            collected_forward.extend(page_ids)
            if not page["has_more"]:
                break
            cursor = page["next_cursor"]

        self.assertEqual(collected_forward, inserted_ids[3:])

        # Both before_id and after_id -> 400
        status, _ = _http_request(
            self.base_url,
            "GET",
            f"/api/channels/{ch_id}/messages?before_id={inserted_ids[5]}&after_id={inserted_ids[1]}",
            token=self.dev_token,
        )
        self.assertEqual(status, 400)

    def test_07_last_member_leave_auto_archives_and_blocks_managerless_join(self) -> None:
        status, ch = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.dev_token,
            body={"name": "자동보관-검증-채널", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        ch_id = int(ch["id"])
        self.created_channel_ids.append(ch_id)

        # Last member (OWNER) leaves -> auto-archived!
        status, leave_res = _http_request(
            self.base_url,
            "DELETE",
            f"/api/channels/{ch_id}/members/2",
            token=self.dev_token,
        )
        self.assertEqual(status, 200)
        self.assertTrue(leave_res["removed"])
        self.assertTrue(leave_res["channel_archived"])

        # Another user attempting to self-join the auto-archived public channel -> 400 (prevents managerless channel!)
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch_id}/members",
            token=self.hong_token,
            body={},
        )
        self.assertEqual(status, 400)

        with SessionLocal() as db:
            row = db.execute(
                sa.text("SELECT is_archived, archived_at FROM channels WHERE id = :id"),
                {"id": ch_id},
            ).mappings().first()
            self.assertTrue(row["is_archived"])
            self.assertIsNotNone(row["archived_at"])

    def test_08_read_position_update_non_regression_and_concurrency(self) -> None:
        status, ch1 = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.dev_token,
            body={"name": "읽음위치-채널1", "channel_type": "PUBLIC", "member_ids": [3]},
        )
        self.assertEqual(status, 201)
        ch1_id = int(ch1["id"])
        self.created_channel_ids.append(ch1_id)

        status, ch2 = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.dev_token,
            body={"name": "읽음위치-채널2", "channel_type": "PUBLIC"},
        )
        self.assertEqual(status, 201)
        ch2_id = int(ch2["id"])
        self.created_channel_ids.append(ch2_id)

        # Create 3 messages in ch1 and 1 message in ch2
        msg_ids: list[int] = []
        for idx in range(3):
            status, m = _http_request(
                self.base_url,
                "POST",
                f"/api/channels/{ch1_id}/messages",
                token=self.dev_token,
                body={"content": f"읽음 테스트 메시지 {idx + 1}"},
            )
            self.assertEqual(status, 201)
            msg_ids.append(int(m["id"]))

        status, ch2_msg = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch2_id}/messages",
            token=self.dev_token,
            body={"content": "다른 채널 메시지"},
        )
        self.assertEqual(status, 201)
        ch2_msg_id = int(ch2_msg["id"])

        # Non-member(admin=1) cannot update read position -> 403
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/channels/{ch1_id}/read",
            token=self.admin_token,
            body={"message_id": msg_ids[0]},
        )
        self.assertEqual(status, 403)

        # user_id spoofing -> 403
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/channels/{ch1_id}/read",
            token=self.hong_token,
            body={"message_id": msg_ids[0], "user_id": 2},
        )
        self.assertEqual(status, 403)

        # Cross-channel message_id -> 400
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/channels/{ch1_id}/read",
            token=self.hong_token,
            body={"message_id": ch2_msg_id},
        )
        self.assertEqual(status, 400)

        # Advance to msg_ids[1] -> updated=True
        status, r1 = _http_request(
            self.base_url,
            "PATCH",
            f"/api/channels/{ch1_id}/read",
            token=self.hong_token,
            body={"message_id": msg_ids[1]},
        )
        self.assertEqual(status, 200)
        self.assertTrue(r1["updated"])
        self.assertEqual(r1["last_read_message_id"], msg_ids[1])

        # Attempting to move backward to msg_ids[0] -> updated=False, stays at msg_ids[1]
        status, r2 = _http_request(
            self.base_url,
            "PATCH",
            f"/api/channels/{ch1_id}/read",
            token=self.hong_token,
            body={"message_id": msg_ids[0]},
        )
        self.assertEqual(status, 200)
        self.assertFalse(r2["updated"])
        self.assertEqual(r2["last_read_message_id"], msg_ids[1])

        # Concurrent read updates for msg_ids[0], msg_ids[1], msg_ids[2] -> DB converges to latest msg_ids[2]!
        barrier = threading.Barrier(3)

        def read_worker(target_mid: int) -> int:
            with SessionLocal() as db:
                barrier.wait(timeout=5)
                res = channel_service.update_read_position(
                    db=db,
                    channel_id=ch1_id,
                    user_id=2,
                    request=ChannelReadUpdateRequest(message_id=target_mid),
                )
                return int(res["last_read_message_id"])

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(read_worker, msg_ids))

        with SessionLocal() as db:
            final_read = db.execute(
                sa.text(
                    "SELECT last_read_message_id FROM channel_members "
                    "WHERE channel_id = :cid AND user_id = 2"
                ),
                {"cid": ch1_id},
            ).scalar()
            self.assertEqual(final_read, msg_ids[2])

    def test_09_parallel_message_write_vs_member_kick_concurrency(self) -> None:
        status, ch = _http_request(
            self.base_url,
            "POST",
            "/api/channels",
            token=self.dev_token,
            body={"name": "강퇴동시성-채널", "channel_type": "PUBLIC", "member_ids": [3]},
        )
        self.assertEqual(status, 201)
        ch_id = int(ch["id"])
        self.created_channel_ids.append(ch_id)

        barrier = threading.Barrier(2)

        def run_race(action: str) -> tuple[str, bool, int]:
            with SessionLocal() as db:
                barrier.wait(timeout=5)
                try:
                    if action == "kick":
                        channel_service.remove_channel_member(
                            db=db,
                            channel_id=ch_id,
                            actor_id=2,
                            target_user_id=3,
                        )
                        return action, True, 200
                    else:
                        message_service.create_message(
                            db=db,
                            channel_id=ch_id,
                            sender_id=3,
                            request=MessageCreate(content="강퇴 동시성 테스트 메시지"),
                        )
                        return action, True, 201
                except HTTPException as exc:
                    return action, False, exc.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict((r[0], (r[1], r[2])) for r in pool.map(run_race, ["kick", "send"]))

        # Kick always succeeds cleanly; send either committed strictly before kick (201) or was rejected after kick (403)
        self.assertTrue(results["kick"][0])
        self.assertIn(results["send"][1], (201, 403))

        # After kick has committed, any subsequent message send MUST be rejected with 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/channels/{ch_id}/messages",
            token=self.hong_token,
            body={"content": "강퇴 완료 후 작성 시도"},
        )
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
