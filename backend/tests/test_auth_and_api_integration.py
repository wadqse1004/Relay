from datetime import datetime, timedelta, timezone
import json
import socket
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

from jose import jwt
import sqlalchemy as sa
import uvicorn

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
        raise RuntimeError("Test uvicorn server did not start in time")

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


class AuthAndApiIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _TestServer()
        cls.srv.start()
        cls.base_url = cls.srv.base_url

        # Seed accounts: 1=시스템관리자, 2=김개발, 3=홍길동
        cls.admin_token = create_access_token(subject="1")
        cls.dev_token = create_access_token(subject="2")
        cls.hong_token = create_access_token(subject="3")

        cls.created_issue_ids: list[int] = []
        cls.created_leave_doc_ids: list[int] = []
        cls.created_user_ids: list[int] = []
        cls.created_notification_ids: list[int] = []

        # Snapshot 홍길동(id=3) leave balance so we restore exact seed state
        with SessionLocal() as db:
            row = db.execute(
                sa.text(
                    "SELECT id, used_days, remaining_days FROM leave_balances "
                    "WHERE user_id = 3 AND year = 2026"
                )
            ).mappings().first()
            cls.original_balance = dict(row) if row else None

            cls.annual_leave_type_id = db.execute(
                sa.text(
                    "SELECT cc.id FROM common_codes cc "
                    "JOIN code_groups cg ON cg.id = cc.group_id "
                    "WHERE cg.code = 'LEAVE_TYPE' AND cc.code = 'ANNUAL'"
                )
            ).scalar()

            cls.issue_mention_type_id = db.execute(
                sa.text(
                    "SELECT cc.id FROM common_codes cc "
                    "JOIN code_groups cg ON cg.id = cc.group_id "
                    "WHERE cg.code = 'NOTIFICATION_TYPE' AND cc.code = 'ISSUE_MENTION'"
                )
            ).scalar()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            with SessionLocal() as db:
                if cls.created_notification_ids:
                    db.execute(
                        sa.text("DELETE FROM notifications WHERE id = ANY(:ids)"),
                        {"ids": cls.created_notification_ids},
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
                if cls.created_leave_doc_ids:
                    db.execute(
                        sa.text(
                            "DELETE FROM leave_requests WHERE approval_document_id = ANY(:ids)"
                        ),
                        {"ids": cls.created_leave_doc_ids},
                    )
                    db.execute(
                        sa.text(
                            "DELETE FROM approval_histories WHERE approval_document_id = ANY(:ids)"
                        ),
                        {"ids": cls.created_leave_doc_ids},
                    )
                    db.execute(
                        sa.text(
                            "DELETE FROM approval_lines WHERE approval_document_id = ANY(:ids)"
                        ),
                        {"ids": cls.created_leave_doc_ids},
                    )
                    db.execute(
                        sa.text("DELETE FROM approval_documents WHERE id = ANY(:ids)"),
                        {"ids": cls.created_leave_doc_ids},
                    )
                if cls.created_user_ids:
                    db.execute(
                        sa.text("DELETE FROM notifications WHERE recipient_id = ANY(:ids)"),
                        {"ids": cls.created_user_ids},
                    )
                    db.execute(
                        sa.text("DELETE FROM user_roles WHERE user_id = ANY(:ids)"),
                        {"ids": cls.created_user_ids},
                    )
                    db.execute(
                        sa.text("DELETE FROM users WHERE id = ANY(:ids)"),
                        {"ids": cls.created_user_ids},
                    )
                if cls.original_balance:
                    db.execute(
                        sa.text(
                            "UPDATE leave_balances "
                            "SET used_days = :used, remaining_days = :rem "
                            "WHERE id = :id"
                        ),
                        {
                            "used": cls.original_balance["used_days"],
                            "rem": cls.original_balance["remaining_days"],
                            "id": cls.original_balance["id"],
                        },
                    )
                db.commit()
        finally:
            cls.srv.stop()

    def _create_temp_user(self, suffix: str, is_active: bool = True, department_id: int = 3) -> int:
        with SessionLocal() as db:
            pw_hash = hash_password("testpass123")
            uid = db.execute(
                sa.text(
                    "INSERT INTO users (employee_no, email, password_hash, name, department_id, is_active) "
                    "VALUES (:emp, :email, :pw, :name, :dept, :active) RETURNING id"
                ),
                {
                    "emp": f"TMP{suffix}",
                    "email": f"tmp_{suffix.lower()}@relay.local",
                    "pw": pw_hash,
                    "name": f"임시사용자{suffix}",
                    "dept": department_id,
                    "active": is_active,
                },
            ).scalar()
            db.commit()
            self.created_user_ids.append(int(uid))
            return int(uid)

    def test_01_auth_me_and_token_validation(self) -> None:
        # Valid /api/auth/me
        status, data = _http_request(self.base_url, "GET", "/api/auth/me", token=self.dev_token)
        self.assertEqual(status, 200)
        self.assertEqual(data["id"], 2)
        self.assertEqual(data["employee_no"], "EMP0002")
        self.assertEqual(data["name"], "김개발")
        self.assertEqual(data["email"], "developer@relay.local")
        self.assertEqual(data["department_id"], 3)
        self.assertEqual(data["department_name"], "EMR팀")
        self.assertIn("DEVELOPER", data["roles"])
        self.assertNotIn("password", data)
        self.assertNotIn("password_hash", data)

        # Missing token -> 401
        status, _ = _http_request(self.base_url, "GET", "/api/auth/me")
        self.assertEqual(status, 401)

        # Forged signature -> 401
        forged = jwt.encode(
            {"sub": "2", "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            "wrong-secret-key",
            algorithm=settings.jwt_algorithm,
        )
        status, _ = _http_request(self.base_url, "GET", "/api/auth/me", token=forged)
        self.assertEqual(status, 401)

        # Expired token -> 401
        expired = create_access_token(subject="2", expires_delta=timedelta(seconds=-10))
        status, _ = _http_request(self.base_url, "GET", "/api/auth/me", token=expired)
        self.assertEqual(status, 401)

        # Wrong token type (refresh) -> 401
        refresh_like = jwt.encode(
            {"sub": "2", "type": "refresh", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        status, _ = _http_request(self.base_url, "GET", "/api/auth/me", token=refresh_like)
        self.assertEqual(status, 401)

        # Non-existent user -> 401
        unknown_user_token = create_access_token(subject="999999")
        status, _ = _http_request(self.base_url, "GET", "/api/auth/me", token=unknown_user_token)
        self.assertEqual(status, 401)

        # Inactive user blocked on login AND /me -> 403
        inactive_id = self._create_temp_user("INACT01", is_active=False)
        status, _ = _http_request(
            self.base_url,
            "POST",
            "/api/auth/login",
            body={"email": "tmp_inact01@relay.local", "password": "testpass123"},
        )
        self.assertEqual(status, 403)

        inactive_token = create_access_token(subject=str(inactive_id))
        status, _ = _http_request(self.base_url, "GET", "/api/auth/me", token=inactive_token)
        self.assertEqual(status, 403)

    def test_02_unauthenticated_api_access_blocked(self) -> None:
        protected_get_paths = [
            "/api/users",
            "/api/users/1",
            "/api/departments",
            "/api/applications",
            "/api/common-codes/LEAVE_TYPE",
            "/api/issues",
            "/api/leaves",
            "/api/leaves/balance?year=2026",
            "/api/approvals/inbox",
            "/api/mentions/targets?q=",
            "/api/notifications",
            "/api/notifications/unread-count",
        ]
        for path in protected_get_paths:
            status, _ = _http_request(self.base_url, "GET", path)
            self.assertEqual(status, 401, f"Expected 401 for unauthenticated GET {path}")

    def test_03_spoofing_attempts_blocked(self) -> None:
        # Leave spoofing
        status, _ = _http_request(
            self.base_url,
            "POST",
            "/api/leaves",
            token=self.hong_token,
            body={
                "user_id": 2,
                "leave_type_id": self.annual_leave_type_id,
                "start_date": "2026-12-28",
                "end_date": "2026-12-28",
                "days": 1,
                "reason": "spoof",
                "approver_ids": [1, 2],
            },
        )
        self.assertEqual(status, 403)

        status, _ = _http_request(
            self.base_url,
            "GET",
            "/api/leaves?user_id=2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        status, _ = _http_request(
            self.base_url,
            "GET",
            "/api/leaves/balance?year=2026&user_id=2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        # Approval inbox spoofing
        status, _ = _http_request(
            self.base_url,
            "GET",
            "/api/approvals/inbox?approver_id=2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        # Issue reporter spoofing
        status, _ = _http_request(
            self.base_url,
            "POST",
            "/api/issues",
            token=self.hong_token,
            body={
                "application_id": 1,
                "issue_type": "BUG",
                "priority": "MEDIUM",
                "title": "spoof reporter",
                "description": "spoof",
                "reporter_id": 2,
            },
        )
        self.assertEqual(status, 403)

        # Notification spoofing
        status, _ = _http_request(
            self.base_url,
            "GET",
            "/api/notifications?recipient_id=2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        status, _ = _http_request(
            self.base_url,
            "GET",
            "/api/notifications/unread-count?recipient_id=2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        status, _ = _http_request(
            self.base_url,
            "PATCH",
            "/api/notifications/read-all?recipient_id=2",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

        # Mention targets ignores client current_user_id and excludes CurrentUser (홍길동=3)
        status, targets = _http_request(
            self.base_url,
            "GET",
            "/api/mentions/targets?q=&current_user_id=2&limit=20",
            token=self.hong_token,
        )
        self.assertEqual(status, 200)
        user_ids = [t["target_id"] for t in targets if t["target_type"] == "USER"]
        self.assertNotIn(3, user_ids)
        self.assertIn(2, user_ids)

    def test_04_leave_and_sequential_approval_with_current_user(self) -> None:
        # 1. 홍길동 creates leave request (no user_id sent)
        status, leave_res = _http_request(
            self.base_url,
            "POST",
            "/api/leaves",
            token=self.hong_token,
            body={
                "leave_type_id": self.annual_leave_type_id,
                "start_date": "2026-12-29",
                "end_date": "2026-12-29",
                "days": 1,
                "reason": "Day20 테스트 연차",
                "approver_ids": [1, 2],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(leave_res["user_id"], 3)
        doc_id = leave_res["approval_document_id"]
        self.created_leave_doc_ids.append(doc_id)

        # 2. 2nd approver (김개발) cannot approve before 1st approver
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/approvals/{doc_id}/approve",
            token=self.dev_token,
            body={"comment": "early approve"},
        )
        self.assertEqual(status, 400)

        # 3. 2nd approver cannot spoof approver_id=1
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/approvals/{doc_id}/approve",
            token=self.dev_token,
            body={"approver_id": 1, "comment": "spoof"},
        )
        self.assertEqual(status, 403)

        # 4. Non-approver (홍길동) gets 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/approvals/{doc_id}/approve",
            token=self.hong_token,
            body={"comment": "self approve"},
        )
        self.assertEqual(status, 403)

        # 5. 1st approver (시스템관리자) sees doc in inbox and approves
        status, admin_inbox = _http_request(
            self.base_url, "GET", "/api/approvals/inbox", token=self.admin_token
        )
        self.assertEqual(status, 200)
        self.assertTrue(any(item["document_id"] == doc_id for item in admin_inbox))

        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/approvals/{doc_id}/approve",
            token=self.admin_token,
            body={"comment": "1차 승인"},
        )
        self.assertEqual(status, 200)

        # 6. Now 2nd approver (김개발) sees doc in inbox and approves
        status, dev_inbox = _http_request(
            self.base_url, "GET", "/api/approvals/inbox", token=self.dev_token
        )
        self.assertEqual(status, 200)
        self.assertTrue(any(item["document_id"] == doc_id for item in dev_inbox))

        status, approved_doc = _http_request(
            self.base_url,
            "POST",
            f"/api/approvals/{doc_id}/approve",
            token=self.dev_token,
            body={"comment": "최종 승인"},
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(approved_doc["completed_at"])

        # Verify balance decremented by 1
        status, bal = _http_request(
            self.base_url, "GET", "/api/leaves/balance?year=2026", token=self.hong_token
        )
        self.assertEqual(status, 200)
        expected_rem = float(self.original_balance["remaining_days"]) - 1.0
        self.assertAlmostEqual(float(bal["remaining_days"]), expected_rem, places=2)

    def test_05_issue_mentions_and_notification_consistency(self) -> None:
        # Create issue as 홍길동 (no reporter_id sent)
        status, issue = _http_request(
            self.base_url,
            "POST",
            "/api/issues",
            token=self.hong_token,
            body={
                "application_id": 1,
                "issue_type": "BUG",
                "priority": "HIGH",
                "title": "Day20 통합 테스트 이슈",
                "description": "JWT 인증 및 알림 정합성 검증",
                "assignee_id": 2,
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(issue["reporter_id"], 3)
        issue_id = issue["id"]
        self.created_issue_ids.append(issue_id)

        # Verify CREATE history actor_id == 3
        status, histories = _http_request(
            self.base_url, "GET", f"/api/issues/{issue_id}/histories", token=self.hong_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(histories[0]["actor_id"], 3)

        # Author spoofing on comment -> 403
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.hong_token,
            body={"author_id": 2, "content": "spoof comment"},
        )
        self.assertEqual(status, 403)

        # Create inactive user in EMR팀 (dept=3) to verify exclusion
        inactive_emr_id = self._create_temp_user("INACTEMR", is_active=False, department_id=3)

        # DEPARTMENT (EMR팀=3) + USER (김개발=2) duplicate mention -> only 김개발 notified once, author & inactive excluded
        status, comment = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.hong_token,
            body={
                "content": "@EMR팀 @김개발 확인 부탁드립니다.",
                "mentions": [
                    {"target_type": "DEPARTMENT", "target_id": 3},
                    {"target_type": "USER", "target_id": 2},
                ],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(comment["author_id"], 3)
        self.assertEqual(comment["mentioned_user_ids"], [2])
        self.assertNotIn(inactive_emr_id, comment["mentioned_user_ids"])

        # Invalid mention target rejected (400)
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.hong_token,
            body={
                "content": "@invalid",
                "mentions": [{"target_type": "USER", "target_id": 999999}],
            },
        )
        self.assertEqual(status, 400)

        # 김개발 sees notification, 홍길동 cannot mark 김개발's notification as read (403)
        status, dev_notifs = _http_request(
            self.base_url, "GET", "/api/notifications?limit=30", token=self.dev_token
        )
        self.assertEqual(status, 200)
        target_notif = next(
            (n for n in dev_notifs if n["entity_id"] == issue_id),
            None,
        )
        self.assertIsNotNone(target_notif)

        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/notifications/{target_notif['id']}/read",
            token=self.hong_token,
        )
        self.assertEqual(status, 403)

    def test_06_unread_count_over_30_and_100_accuracy(self) -> None:
        # Dedicated temporary active user for 105 unread notifications test
        temp_uid = self._create_temp_user("UNREAD105", is_active=True, department_id=4)
        temp_token = create_access_token(subject=str(temp_uid))

        now = datetime.now()
        with SessionLocal() as db:
            for i in range(105):
                nid = db.execute(
                    sa.text(
                        "INSERT INTO notifications "
                        "(recipient_id, sender_id, notification_type_id, title, message, "
                        " entity_type, entity_id, is_read, is_active, created_by, created_at, updated_by, updated_at) "
                        "VALUES (:rid, 3, :tid, :title, :msg, 'ISSUE', 1, FALSE, TRUE, 3, :ts, 3, :ts) "
                        "RETURNING id"
                    ),
                    {
                        "rid": temp_uid,
                        "tid": self.issue_mention_type_id,
                        "title": f"대량 알림 #{i + 1}",
                        "msg": f"테스트 메시지 #{i + 1}",
                        "ts": now + timedelta(seconds=i),
                    },
                ).scalar()
                self.created_notification_ids.append(int(nid))
            db.commit()

        # List limited to 30, but unread-count returns exact 105
        status, items = _http_request(
            self.base_url, "GET", "/api/notifications?limit=30", token=temp_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(items), 30)

        status, count_res = _http_request(
            self.base_url, "GET", "/api/notifications/unread-count", token=temp_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(count_res["unread_count"], 105)

        # Single read -> 104 (and idempotent on repeat)
        first_id = items[0]["id"]
        status, read_res = _http_request(
            self.base_url, "PATCH", f"/api/notifications/{first_id}/read", token=temp_token
        )
        self.assertEqual(status, 200)
        self.assertTrue(read_res["is_read"])

        status, _ = _http_request(
            self.base_url, "PATCH", f"/api/notifications/{first_id}/read", token=temp_token
        )
        self.assertEqual(status, 200)

        status, count_res = _http_request(
            self.base_url, "GET", "/api/notifications/unread-count", token=temp_token
        )
        self.assertEqual(count_res["unread_count"], 104)

        # Read-all -> 0
        status, read_all_res = _http_request(
            self.base_url, "PATCH", "/api/notifications/read-all", token=temp_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(read_all_res["updated_count"], 104)

        status, count_res = _http_request(
            self.base_url, "GET", "/api/notifications/unread-count", token=temp_token
        )
        self.assertEqual(count_res["unread_count"], 0)


if __name__ == "__main__":
    unittest.main()
