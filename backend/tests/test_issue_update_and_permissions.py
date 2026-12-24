import json
import socket
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from pydantic import ValidationError
import sqlalchemy as sa
import uvicorn

from app.core.config import Settings
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app as asgi_app
from app.schemas.issue import IssueCommentCreate
from app.schemas.mention import MentionInput
from app.services import issue_service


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
        raise RuntimeError("Test server did not start in time")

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


class IssueUpdateAndPermissionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.srv = _TestServer()
        cls.srv.start()
        cls.base_url = cls.srv.base_url
        cls.admin_token = create_access_token(subject="1")  # MANAGER + SYSTEM_ADMIN
        cls.dev_token = create_access_token(subject="2")    # DEVELOPER
        cls.hong_token = create_access_token(subject="3")   # EMPLOYEE
        cls.created_issue_ids: list[int] = []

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
                db.commit()
        finally:
            cls.srv.stop()

    def _create_test_issue(self, title: str = "Day21 권한/수정 테스트 이슈") -> int:
        status, issue = _http_request(
            self.base_url,
            "POST",
            "/api/issues",
            token=self.hong_token,
            body={
                "application_id": 1,
                "issue_type": "BUG",
                "priority": "MEDIUM",
                "title": title,
                "description": "이슈 수정 및 권한 검증 테스트",
            },
        )
        self.assertEqual(status, 201)
        issue_id = int(issue["id"])
        self.created_issue_ids.append(issue_id)
        return issue_id

    def test_01_issue_update_rbac_and_validation(self) -> None:
        issue_id = self._create_test_issue("RBAC 검증 이슈")

        # 일반 EMPLOYEE는 PATCH 불가 (403)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.hong_token,
            body={"status": "IN_PROGRESS"},
        )
        self.assertEqual(status, 403)

        # actor_id 위조 차단 (403)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "IN_PROGRESS", "actor_id": 1},
        )
        self.assertEqual(status, 403)

        # 미존재 이슈 (404)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            "/api/issues/999999",
            token=self.dev_token,
            body={"status": "IN_PROGRESS"},
        )
        self.assertEqual(status, 404)

        # 잘못된 상태/우선순위/담당자 (400)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "INVALID_STATUS"},
        )
        self.assertEqual(status, 400)

        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"priority": "INVALID_PRIORITY"},
        )
        self.assertEqual(status, 400)

        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"assignee_id": 999999},
        )
        self.assertEqual(status, 400)

    def test_02_status_transitions_timestamps_histories_and_rollback(self) -> None:
        issue_id = self._create_test_issue("상태전이/이력/롤백 검증 이슈")

        # 허용되지 않는 전이: OPEN -> RESOLVED (400)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "RESOLVED"},
        )
        self.assertEqual(status, 400)

        # 다중 필드 단일 트랜잭션 변경: status + assignee + priority
        status, updated = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={
                "status": "IN_PROGRESS",
                "assignee_id": 2,
                "priority": "URGENT",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["status_code"], "IN_PROGRESS")
        self.assertEqual(updated["assignee_id"], 2)
        self.assertEqual(updated["priority_code"], "URGENT")

        status, histories = _http_request(
            self.base_url,
            "GET",
            f"/api/issues/{issue_id}/histories",
            token=self.dev_token,
        )
        self.assertEqual(status, 200)
        # CREATE + STATUS_CHANGE + ASSIGN + PRIORITY_CHANGE = 4건
        self.assertEqual(len(histories), 4)
        self.assertEqual(
            [h["action"] for h in histories],
            ["CREATE", "STATUS_CHANGE", "ASSIGN", "PRIORITY_CHANGE"],
        )
        self.assertTrue(all(h["actor_id"] == 2 for h in histories[1:]))

        # 동일 값 재전송 시 불필요한 이력 생성 금지
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={
                "status": "IN_PROGRESS",
                "assignee_id": 2,
                "priority": "URGENT",
            },
        )
        self.assertEqual(status, 200)
        status, histories_after_noop = _http_request(
            self.base_url,
            "GET",
            f"/api/issues/{issue_id}/histories",
            token=self.dev_token,
        )
        self.assertEqual(len(histories_after_noop), 4)

        # 부분 실패 시 전체 rollback 검증 (유효 status + 무효 assignee_id)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "IN_REVIEW", "assignee_id": 999999},
        )
        self.assertEqual(status, 400)
        status, after_fail = _http_request(
            self.base_url, "GET", f"/api/issues/{issue_id}", token=self.dev_token
        )
        self.assertEqual(after_fail["status_code"], "IN_PROGRESS")
        status, histories_after_fail = _http_request(
            self.base_url,
            "GET",
            f"/api/issues/{issue_id}/histories",
            token=self.dev_token,
        )
        self.assertEqual(len(histories_after_fail), 4)

        # 담당자 배정 해제 (assignee_id: null)
        status, unassigned = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"assignee_id": None},
        )
        self.assertEqual(status, 200)
        self.assertIsNone(unassigned["assignee_id"])

        # IN_PROGRESS -> IN_REVIEW -> RESOLVED (resolved_at 기록)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "IN_REVIEW"},
        )
        self.assertEqual(status, 200)

        status, resolved = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "RESOLVED"},
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(resolved["resolved_at"])
        self.assertIsNone(resolved["closed_at"])

        # RESOLVED -> IN_PROGRESS 재오픈 시 resolved_at 초기화
        status, reopened_in_progress = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "IN_PROGRESS"},
        )
        self.assertEqual(status, 200)
        self.assertIsNone(reopened_in_progress["resolved_at"])

        # 다시 RESOLVED -> CLOSED (resolved_at, closed_at 모두 존재)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "RESOLVED"},
        )
        self.assertEqual(status, 200)
        status, closed = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "CLOSED"},
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(closed["resolved_at"])
        self.assertIsNotNone(closed["closed_at"])

        # DEVELOPER는 CLOSED -> OPEN 재오픈 불가 (403)
        status, _ = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.dev_token,
            body={"status": "OPEN"},
        )
        self.assertEqual(status, 403)

        # MANAGER/SYSTEM_ADMIN은 CLOSED -> OPEN 재오픈 가능 + resolved_at/closed_at 초기화
        status, reopened = _http_request(
            self.base_url,
            "PATCH",
            f"/api/issues/{issue_id}",
            token=self.admin_token,
            body={"status": "OPEN"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(reopened["status_code"], "OPEN")
        self.assertIsNone(reopened["resolved_at"])
        self.assertIsNone(reopened["closed_at"])

    def test_03_internal_comments_and_mention_notification_isolation(self) -> None:
        issue_id = self._create_test_issue("내부 메모 권한 검증 이슈")

        # 일반 EMPLOYEE는 내부 메모 작성 불가 (403)
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.hong_token,
            body={"content": "권한 없는 내부 메모", "is_internal": True},
        )
        self.assertEqual(status, 403)

        # DEVELOPER가 내부 메모 작성 + EMR팀(홍길동 포함) 및 시스템관리자 멘션
        status, internal_comment = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.dev_token,
            body={
                "content": "@EMR팀 @시스템관리자 내부 검토 메모",
                "is_internal": True,
                "mentions": [
                    {"target_type": "DEPARTMENT", "target_id": 3},
                    {"target_type": "USER", "target_id": 1},
                ],
            },
        )
        self.assertEqual(status, 201)
        self.assertTrue(internal_comment["is_internal"])
        # 홍길동(id=3, EMPLOYEE)은 내부 메모 알림 대상에서 제외, 시스템관리자(id=1)만 포함
        self.assertEqual(internal_comment["mentioned_user_ids"], [1])

        # 일반 댓글 1건 추가
        status, _ = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.dev_token,
            body={"content": "일반 공개 댓글", "is_internal": False},
        )
        self.assertEqual(status, 201)

        # EMPLOYEE 조회 시 내부 메모 비노출 (일반 댓글 1건만 반환)
        status, emp_comments = _http_request(
            self.base_url,
            "GET",
            f"/api/issues/{issue_id}/comments",
            token=self.hong_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(emp_comments), 1)
        self.assertFalse(emp_comments[0]["is_internal"])

        # DEVELOPER / ADMIN 조회 시 내부 메모 포함 2건 반환
        status, admin_comments = _http_request(
            self.base_url,
            "GET",
            f"/api/issues/{issue_id}/comments",
            token=self.admin_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(admin_comments), 2)

        # 홍길동(EMPLOYEE) 알림 목록에 내부 메모 알림 미전달 확인
        status, hong_notifs = _http_request(
            self.base_url, "GET", "/api/notifications?limit=30", token=self.hong_token
        )
        self.assertEqual(status, 200)
        self.assertFalse(any(n["entity_id"] == issue_id for n in hong_notifs))

        # 관리자 알림 목록에는 전달됨
        status, admin_notifs = _http_request(
            self.base_url, "GET", "/api/notifications?limit=30", token=self.admin_token
        )
        self.assertEqual(status, 200)
        self.assertTrue(any(n["entity_id"] == issue_id for n in admin_notifs))

    def test_04_all_mention_permission_and_autocomplete_visibility(self) -> None:
        issue_id = self._create_test_issue("@all 멘션 권한 검증 이슈")

        # EMPLOYEE / DEVELOPER에게는 autocomplete에 ALL 미노출
        for token in (self.hong_token, self.dev_token):
            status, targets = _http_request(
                self.base_url, "GET", "/api/mentions/targets?q=&limit=20", token=token
            )
            self.assertEqual(status, 200)
            self.assertFalse(any(t["target_type"] == "ALL" for t in targets))

            # 직접 API 호출로 ALL 전송 시 403 차단
            status, _ = _http_request(
                self.base_url,
                "POST",
                f"/api/issues/{issue_id}/comments",
                token=token,
                body={
                    "content": "@all 무단 호출",
                    "mentions": [{"target_type": "ALL", "target_id": None}],
                },
            )
            self.assertEqual(status, 403)

        # MANAGER/SYSTEM_ADMIN은 autocomplete에 ALL 노출 + 전송 허용
        status, admin_targets = _http_request(
            self.base_url,
            "GET",
            "/api/mentions/targets?q=&limit=20",
            token=self.admin_token,
        )
        self.assertEqual(status, 200)
        self.assertTrue(any(t["target_type"] == "ALL" for t in admin_targets))

        status, res = _http_request(
            self.base_url,
            "POST",
            f"/api/issues/{issue_id}/comments",
            token=self.admin_token,
            body={
                "content": "@all 관리자 전체 공지",
                "mentions": [{"target_type": "ALL", "target_id": None}],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(res["mentioned_user_ids"], [2, 3])

    def test_05_notification_failure_rolls_back_comment_transaction(self) -> None:
        issue_id = self._create_test_issue("알림 실패 롤백 테스트 이슈")

        with SessionLocal() as db:
            with patch(
                "app.services.notification_service.create_issue_mention_notifications",
                side_effect=RuntimeError("forced notification failure"),
            ):
                with self.assertRaises(Exception):
                    issue_service.create_issue_comment(
                        db=db,
                        issue_id=issue_id,
                        author_id=3,
                        request=IssueCommentCreate(
                            content="@김개발 롤백 확인",
                            mentions=[MentionInput(target_type="USER", target_id=2)],
                        ),
                    )

        # 댓글과 알림 모두 롤백되어 0건이어야 함
        with SessionLocal() as db:
            c_count = db.execute(
                sa.text("SELECT count(*) FROM issue_comments WHERE issue_id = :id"),
                {"id": issue_id},
            ).scalar()
            n_count = db.execute(
                sa.text(
                    "SELECT count(*) FROM notifications "
                    "WHERE entity_type = 'ISSUE' AND entity_id = :id"
                ),
                {"id": issue_id},
            ).scalar()
            self.assertEqual(c_count, 0)
            self.assertEqual(n_count, 0)

    def test_06_production_secret_validation(self) -> None:
        with self.assertRaises(ValidationError):
            Settings(
                _env_file=None,
                app_env="production",
                database_url="postgresql+psycopg://u:p@localhost:5432/relay",
                jwt_secret_key="short-weak-key",
            )

        valid_prod = Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://u:p@localhost:5432/relay",
            jwt_secret_key="a" * 40,
            cors_origins="https://relay.example.com, https://admin.example.com/",
        )
        self.assertEqual(
            valid_prod.cors_origin_list,
            ["https://relay.example.com", "https://admin.example.com"],
        )


if __name__ == "__main__":
    unittest.main()
