"""
Relay Day 28 — Collaboration Integration & Distributed Recovery E2E Test Suite

시나리오 구성 (Day 28 Section 11):
- Scenario A: 직원(EMPLOYEE, 홍길동) 업무 흐름 (연차 신청, 결재 상태, 이슈 등록, 일반 댓글·멘션, 공개 채널 참여, 메시지·스레드, Presence, 로그아웃)
- Scenario B: 개발자(DEVELOPER, 김개발) 협업 흐름 (이슈 상태·우선순위 변경, 내부 댓글·멘션 권한 격리, 채팅 수정/Soft Delete/리액션/스레드, 변경 이력)
- Scenario C: 관리자(MANAGER/SYSTEM_ADMIN, 시스템관리자) 업무 흐름 (1·2차 순차 결재 승인 및 연차 잔액 차감, 이슈 상태 관리, @all 멘션, 비공개 채널 초대/강퇴, 권한 우회 403 차단)
- Scenario D: 분산 장애 복구 (독립 Backend 2대 + 격리된 임시 Redis 컨테이너 stop/start + 2 Frontend + 2 Chrome:
              Redis 장애 중 DB 저장된 신규 채팅·수정·삭제·리액션·스레드·알림·강퇴를
              브라우저 새로고침 없이 자동 복구 + Presence UNKNOWN→ONLINE + 콘솔 예외 0건 검증)
- Scenario E: 인증 및 계정 격리 (로그아웃 및 계정 전환 시 이전 사용자 데이터/소켓 미노출, 만료/위조 JWT 401, 타인 ID 위조 403)

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_collaboration_integration_e2e.py
"""

import asyncio
from datetime import date, timedelta
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

import sqlalchemy as sa

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")

sys.path.insert(0, os.path.join(ROOT_DIR, "tests", "e2e"))
os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)

from app.core.database import SessionLocal
from app.core.security import create_access_token
from test_distributed_e2e import ui_login_at
from test_realtime_chat_e2e import (
    CDPBrowser,
    select_channel_ui,
    send_chat_message_ui,
)

BACKEND_A_URL = "http://127.0.0.1:8000"
BACKEND_B_URL = "http://127.0.0.1:8001"
FRONTEND_A_URL = "http://localhost:5173"
FRONTEND_B_URL = "http://localhost:5174"


def _api(
    base_url: str,
    method: str,
    path: str,
    token: str | None = None,
    body: dict | None = None,
) -> tuple[int, object]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url}{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else None
        except Exception:
            payload = raw
        return err.code, payload


async def ui_logout(browser: CDPBrowser) -> None:
    await browser.eval(
        """(() => {
          const btn = Array.from(document.querySelectorAll('button')).find(
            (b) => b.textContent && b.textContent.trim() === '로그아웃'
          );
          if (btn) btn.click();
          return Boolean(btn);
        })()"""
    )
    await browser.wait_for(
        "window.location.pathname === '/login'",
        desc="redirected to /login after logout",
    )


async def run_collaboration_integration_e2e() -> None:
    redis_port = 16391
    redis_container = f"Relay-Redis-Day28-{os.getpid()}"
    redis_url = f"redis://127.0.0.1:{redis_port}/0"
    prefix = f"relay_day28_e2e_{os.getpid()}_{int(time.time())}"

    # 1. 격리된 임시 Redis 컨테이너 기동 (기존 Relay-Redis에 영향 없음)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            redis_container,
            "-p",
            f"127.0.0.1:{redis_port}:6379",
            "redis:7.4.2-alpine",
            "redis-server",
            "--save",
            "",
            "--appendonly",
            "no",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )

    # DB 원본 상태 스냅샷 (last_seen_at 및 당해 연차 잔액 보존)
    current_year = date.today().year
    created_temp_balance_id: int | None = None
    with SessionLocal() as db:
        rows = db.execute(
            sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
        ).all()
        original_last_seen = {int(uid): ts for uid, ts in rows}

        bal_rows = db.execute(
            sa.text(
                "SELECT id, user_id, used_days, remaining_days FROM leave_balances "
                "WHERE user_id IN (1, 2, 3) AND year = :yr"
            ),
            {"yr": current_year},
        ).all()
        original_balances = {
            int(bid): (used, rem) for bid, _, used, rem in bal_rows
        }
        if not any(int(uid) == 3 for _, uid, _, _ in bal_rows):
            temp_bal_id = db.execute(
                sa.text(
                    "INSERT INTO leave_balances (user_id, year, total_days, used_days, remaining_days) "
                    "VALUES (3, :yr, 15.00, 1.00, 14.00) RETURNING id"
                ),
                {"yr": current_year},
            ).scalar()
            db.commit()
            created_temp_balance_id = int(temp_bal_id)

    common_backend_env = os.environ.copy()
    common_backend_env.update(
        {
            "CORS_ORIGINS": (
                "http://localhost:5173,http://127.0.0.1:5173,"
                "http://localhost:5174,http://127.0.0.1:5174"
            ),
            "PRESENCE_STORE_BACKEND": "redis",
            "SOCKETIO_MANAGER_BACKEND": "redis",
            "REDIS_URL": redis_url,
            "REDIS_KEY_PREFIX": prefix,
            "REDIS_SOCKETIO_CHANNEL": f"{prefix}:socketio",
            "PRESENCE_SESSION_TTL_SECONDS": "6",
            "PRESENCE_HEARTBEAT_INTERVAL_SECONDS": "1",
            "PRESENCE_SWEEP_INTERVAL_SECONDS": "1",
            "SOCKETIO_PING_INTERVAL": "5",
            "SOCKETIO_PING_TIMEOUT": "5",
        }
    )

    uvicorn_bin = os.path.join(BACKEND_DIR, ".venv", "bin", "uvicorn")
    backend_a = subprocess.Popen(
        [
            uvicorn_bin,
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
            "--log-level",
            "warning",
        ],
        cwd=BACKEND_DIR,
        env={**common_backend_env, "INSTANCE_ID": "day28-node-a"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    backend_b = subprocess.Popen(
        [
            uvicorn_bin,
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8001",
            "--log-level",
            "warning",
        ],
        cwd=BACKEND_DIR,
        env={**common_backend_env, "INSTANCE_ID": "day28-node-b"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_a = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1"],
        cwd=FRONTEND_DIR,
        env={**os.environ, "VITE_API_BASE_URL": BACKEND_A_URL},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_b = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", "5174", "--host", "127.0.0.1"],
        cwd=FRONTEND_DIR,
        env={**os.environ, "VITE_API_BASE_URL": BACKEND_B_URL},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    created_channel_ids: list[int] = []
    created_issue_ids: list[int] = []
    created_doc_ids: list[int] = []
    created_leave_ids: list[int] = []

    b_a = CDPBrowser("day28_browser_a", 9271)
    b_b = CDPBrowser("day28_browser_b", 9272)

    try:
        # 서비스 기동 대기
        for url in (
            f"{BACKEND_A_URL}/health",
            f"{BACKEND_B_URL}/health",
            FRONTEND_A_URL,
            FRONTEND_B_URL,
        ):
            deadline = time.time() + 20.0
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(url, timeout=1) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(0.2)
            else:
                raise RuntimeError(f"Service not ready: {url}")

        # 토큰 발급
        _, login_admin = _api(
            BACKEND_A_URL,
            "POST",
            "/api/auth/login",
            body={"email": "admin@relay.local", "password": "password123"},
        )
        _, login_dev = _api(
            BACKEND_B_URL,
            "POST",
            "/api/auth/login",
            body={"email": "developer@relay.local", "password": "password123"},
        )
        _, login_emp = _api(
            BACKEND_A_URL,
            "POST",
            "/api/auth/login",
            body={"email": "employee@relay.local", "password": "password123"},
        )
        admin_token = login_admin["access_token"]
        dev_token = login_dev["access_token"]
        emp_token = login_emp["access_token"]

        await b_a.start()
        await b_b.start()

        # =====================================================================
        # Scenario A — 직원(EMPLOYEE, 홍길동) 업무 흐름
        # =====================================================================
        await ui_login_at(b_a, FRONTEND_A_URL, "employee@relay.local", "password123")
        await ui_login_at(b_b, FRONTEND_B_URL, "developer@relay.local", "password123")

        # 1) 홍길동 연차 잔액 확인 및 연차 신청
        st, emp_bal_before = _api(
            BACKEND_A_URL, "GET", f"/api/leaves/balance?year={current_year}", emp_token
        )
        assert st == 200, f"balance failed: {st}"
        initial_rem = float(emp_bal_before["remaining_days"])

        st, leave_types = _api(
            BACKEND_A_URL, "GET", "/api/common-codes/LEAVE_TYPE", emp_token
        )
        assert st == 200 and len(leave_types) > 0
        annual_type_id = leave_types[0]["id"]

        leave_day = str(date(current_year, 12, 29))
        st, leave_res = _api(
            BACKEND_A_URL,
            "POST",
            "/api/leaves",
            emp_token,
            {
                "leave_type_id": annual_type_id,
                "start_date": leave_day,
                "end_date": leave_day,
                "days": 1,
                "reason": "Day28 통합 연차 테스트",
                "approver_ids": [2, 1],
            },
        )
        assert st == 201, f"leave create failed: {st} {leave_res}"
        created_leave_ids.append(leave_res["id"])
        created_doc_ids.append(leave_res["approval_document_id"])

        # 연차 페이지 UI에 PENDING 신청 내역 확인
        await b_a.goto(f"{FRONTEND_A_URL}/leave")
        await b_a.wait_for(
            "document.body.innerText.includes('Day28 통합 연차 테스트')",
            desc="Leave request visible in LeavePage UI",
        )

        # 2) 홍길동 이슈 생성 + 일반 댓글/허용 멘션 (@김개발)
        st, apps = _api(BACKEND_A_URL, "GET", "/api/applications", emp_token)
        assert st == 200 and len(apps) > 0
        st, issue_res = _api(
            BACKEND_A_URL,
            "POST",
            "/api/issues",
            emp_token,
            {
                "application_id": apps[0]["id"],
                "issue_type": "BUG",
                "priority": "MEDIUM",
                "title": "Day28 통합 협업 이슈",
                "description": "직원-개발자-관리자 통합 흐름 검증",
                "assignee_id": 2,
            },
        )
        assert st == 201, f"issue create failed: {st} {issue_res}"
        issue_id = issue_res["id"]
        created_issue_ids.append(issue_id)

        st, emp_comment = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/issues/{issue_id}/comments",
            emp_token,
            {
                "content": "@김개발 Day28 이슈 확인 부탁드립니다.",
                "is_internal": False,
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201, f"emp comment failed: {st} {emp_comment}"
        # 개발자 브라우저(Node B)의 NotificationBell에 교차 노드 실시간 알림 배지 반영 확인
        await b_b.wait_for(
            "document.querySelector('.notification-badge') !== null",
            desc="Developer receives cross-node mention notification badge",
        )

        # 3) 공개 채널 생성(관리자) -> 홍길동 참여 -> 메시지 및 스레드 작성
        st, pub_ch = _api(
            BACKEND_A_URL,
            "POST",
            "/api/channels",
            admin_token,
            {
                "name": f"day28-collab-pub-{os.getpid()}",
                "description": "Day28 통합 협업 공개 채널",
                "channel_type": "PUBLIC",
                "member_ids": [2],
            },
        )
        assert st == 201
        pub_cid = pub_ch["id"]
        created_channel_ids.append(pub_cid)

        st, _ = _api(
            BACKEND_A_URL, "POST", f"/api/channels/{pub_cid}/members", emp_token, {}
        )
        assert st == 201

        await b_a.goto(f"{FRONTEND_A_URL}/chat")
        await b_b.goto(f"{FRONTEND_B_URL}/chat")
        await select_channel_ui(b_a, pub_ch["name"])
        await select_channel_ui(b_b, pub_ch["name"])

        await send_chat_message_ui(b_a, "Day28 직원 첫 메시지")
        await b_b.wait_for(
            "document.body.innerText.includes('Day28 직원 첫 메시지')",
            desc="Dev receives employee chat message cross-node",
        )
        print("[PASS] Scenario A — Employee workflow (leave, issue, mention, chat, presence)")

        # =====================================================================
        # Scenario B — 개발자(DEVELOPER, 김개발) 협업 흐름
        # =====================================================================
        # 1) 상태(OPEN -> IN_PROGRESS) 및 우선순위(HIGH) 변경
        st, updated_issue = _api(
            BACKEND_B_URL,
            "PATCH",
            f"/api/issues/{issue_id}",
            dev_token,
            {"status": "IN_PROGRESS", "priority": "HIGH"},
        )
        assert st == 200 and updated_issue["status_code"] == "IN_PROGRESS"
        assert updated_issue["priority_code"] == "HIGH"

        # 2) 내부 댓글 + 멘션(관리자 + 직원 동시 멘션 -> 직원은 권한 없어 알림/열람 제외!)
        st, internal_c = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/issues/{issue_id}/comments",
            dev_token,
            {
                "content": "내부 디버깅 메모 @시스템관리자 @홍길동",
                "is_internal": True,
                "mentions": [
                    {"target_type": "USER", "target_id": 1},
                    {"target_type": "USER", "target_id": 3},
                ],
            },
        )
        assert st == 201
        assert internal_c["mentioned_user_ids"] == [1], (
            f"Employee must be excluded from internal comment mentions: {internal_c}"
        )

        # 직원 조회 시 내부 메모 비노출 검증
        st, emp_comments_view = _api(
            BACKEND_A_URL, "GET", f"/api/issues/{issue_id}/comments", emp_token
        )
        assert st == 200
        assert all(not c["is_internal"] for c in emp_comments_view)

        # 변경 이력 검증 (CREATE, STATUS_CHANGE, PRIORITY_CHANGE)
        st, histories = _api(
            BACKEND_B_URL, "GET", f"/api/issues/{issue_id}/histories", dev_token
        )
        assert st == 200
        actions = {h["action"] for h in histories}
        assert {"CREATE", "STATUS_CHANGE", "PRIORITY_CHANGE"}.issubset(actions)

        # 3) 채팅 수정/Soft Delete/리액션/스레드 답글
        st, dev_msg = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages",
            dev_token,
            {"content": "개발자 원본 메시지"},
        )
        assert st == 201
        st, dev_del_msg = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages",
            dev_token,
            {"content": "곧 삭제될 개발자 메시지"},
        )
        assert st == 201

        await b_a.wait_for(
            "document.body.innerText.includes('개발자 원본 메시지')",
            desc="Hong sees dev message before edit",
        )
        st, _ = _api(
            BACKEND_B_URL,
            "PATCH",
            f"/api/channels/{pub_cid}/messages/{dev_msg['id']}",
            dev_token,
            {"content": "개발자 수정 완료 메시지"},
        )
        assert st == 200
        st, _ = _api(
            BACKEND_B_URL,
            "DELETE",
            f"/api/channels/{pub_cid}/messages/{dev_del_msg['id']}",
            dev_token,
        )
        assert st == 200
        st, _ = _api(
            BACKEND_B_URL,
            "PUT",
            f"/api/channels/{pub_cid}/messages/{dev_msg['id']}/reactions",
            dev_token,
            {"emoji": "👍"},
        )
        assert st == 200
        st, _ = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages/{dev_msg['id']}/replies",
            dev_token,
            {"content": "개발자 스레드 답글 1"},
        )
        assert st == 201

        await b_a.wait_for(
            """document.body.innerText.includes('개발자 수정 완료 메시지') &&
               !document.body.innerText.includes('곧 삭제될 개발자 메시지') &&
               document.body.innerText.includes('삭제된 메시지입니다.') &&
               document.body.innerText.includes('답글 1개')""",
            desc="Hong receives cross-node edit/delete/thread realtime updates",
        )
        print("[PASS] Scenario B — Developer workflow (issue update, internal comment isolation, chat edit/delete/reaction/thread)")

        # =====================================================================
        # Scenario C — 관리자(MANAGER/SYSTEM_ADMIN) 업무 흐름 & 권한 우회 차단
        # =====================================================================
        # 1) 1차(김개발) -> 2차(관리자) 순차 결재 승인 및 연차 잔액 차감 정합성
        #    (먼저 2차 관리자가 1차 미처리 상태에서 승인 시도 -> 400 차단 확인)
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/approvals/{leave_res['approval_document_id']}/approve",
            admin_token,
            {"comment": "선승인 시도"},
        )
        assert st == 400, f"Out-of-order approval must fail with 400, got {st}"

        st, _ = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/approvals/{leave_res['approval_document_id']}/approve",
            dev_token,
            {"comment": "1차 승인"},
        )
        assert st == 200
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/approvals/{leave_res['approval_document_id']}/approve",
            admin_token,
            {"comment": "2차 최종 승인"},
        )
        assert st == 200

        st, emp_bal_after = _api(
            BACKEND_A_URL, "GET", f"/api/leaves/balance?year={current_year}", emp_token
        )
        assert st == 200
        assert abs(float(emp_bal_after["remaining_days"]) - (initial_rem - 1.0)) < 1e-6

        # 2) @all 멘션: 직원은 403 차단, 관리자는 허용
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/issues/{issue_id}/comments",
            emp_token,
            {
                "content": "@all 무단 전체 멘션 시도",
                "mentions": [{"target_type": "ALL"}],
            },
        )
        assert st == 403, f"Employee @all mention must return 403, got {st}"

        st, admin_all_comment = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/issues/{issue_id}/comments",
            admin_token,
            {
                "content": "@all 관리자 공지 멘션",
                "mentions": [{"target_type": "ALL"}],
            },
        )
        assert st == 201 and 2 in admin_all_comment["mentioned_user_ids"] and 3 in admin_all_comment["mentioned_user_ids"]

        # 3) 직원의 이슈 수정 직접 API 호출 차단(403)
        st, _ = _api(
            BACKEND_A_URL,
            "PATCH",
            f"/api/issues/{issue_id}",
            emp_token,
            {"priority": "LOW"},
        )
        assert st == 403, f"Employee issue patch must return 403, got {st}"

        # 4) 비공개 채널 생성(관리자) + 홍길동 초대 (이후 Scenario D 장애 중 강퇴 대상)
        st, priv_ch = _api(
            BACKEND_A_URL,
            "POST",
            "/api/channels",
            admin_token,
            {
                "name": f"day28-outage-priv-{os.getpid()}",
                "description": "Redis 장애 중 강퇴 복구 검증용 비공개 채널",
                "channel_type": "PRIVATE",
                "member_ids": [3],
            },
        )
        assert st == 201
        priv_cid = priv_ch["id"]
        created_channel_ids.append(priv_cid)

        # 비멤버 김개발의 비공개 채널 접근 차단(403)
        st, _ = _api(
            BACKEND_B_URL, "GET", f"/api/channels/{priv_cid}/messages", dev_token
        )
        assert st == 403
        print("[PASS] Scenario C — Admin workflow (sequential approval + leave balance, @all RBAC, private channel isolation)")

        # =====================================================================
        # Scenario D — 분산 Redis 장애 중 누락 이벤트의 새로고침 없는 자동 복구 (Section 5.1)
        # =====================================================================
        # 홍길동은 현재 pub_cid를 보고 있으며, NotificationBell 기존 알림을 모두 읽음 처리하여 0건 기준선 확보
        st, _ = _api(BACKEND_A_URL, "PATCH", "/api/notifications/read-all", emp_token)
        assert st == 200
        # 홍길동 화면에 새 메시지 2건 미리 배치 (장애 중 수정/삭제 대상)
        st, outage_edit_target = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages",
            dev_token,
            {"content": "장애-전-수정대상-원본"},
        )
        assert st == 201
        st, outage_del_target = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages",
            dev_token,
            {"content": "장애-전-삭제대상-원본"},
        )
        assert st == 201
        await b_a.wait_for(
            """document.body.innerText.includes('장애-전-수정대상-원본') &&
               document.body.innerText.includes('장애-전-삭제대상-원본')""",
            desc="Hong sees pre-outage target messages",
        )
        # 홍길동 사이드바에 priv_ch도 표시되도록 새로 로드 1회 확인
        await b_a.goto(f"{FRONTEND_A_URL}/chat")
        await select_channel_ui(b_a, pub_ch["name"])
        await b_a.wait_for(
            f"document.body.innerText.includes({json.dumps(priv_ch['name'])})",
            desc="Hong sees private channel in sidebar before outage",
        )

        # 1) 격리된 Redis 컨테이너 중단! (Backend A/B Socket 연결은 그대로 유지됨)
        subprocess.run(["docker", "stop", redis_container], check=True, stdout=subprocess.DEVNULL)

        # Presence 503 및 브라우저 UNKNOWN 전환 확인
        deadline = time.time() + 10.0
        while time.time() < deadline:
            st_p, _ = _api(BACKEND_A_URL, "GET", "/api/presence", emp_token)
            if st_p == 503:
                break
            await asyncio.sleep(0.3)
        assert st_p == 503, f"Expected 503 during Redis outage, got {st_p}"

        await b_a.wait_for(
            """(() => {
              const el = document.querySelector('.header-user-name-with-presence [data-presence-status]');
              return el && el.getAttribute('data-presence-status') === 'UNKNOWN';
            })()""",
            timeout=10.0,
            desc="Hong header Presence degrades to UNKNOWN during Redis outage",
        )

        # 2) Redis 장애 중 PostgreSQL REST API로 7가지 협업 변경 실행 (Pub/Sub 유실 구간!)
        st, missed_new = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages",
            dev_token,
            {"content": "Redis-장애중-저장된-신규메시지"},
        )
        assert st == 201
        st, _ = _api(
            BACKEND_B_URL,
            "PATCH",
            f"/api/channels/{pub_cid}/messages/{outage_edit_target['id']}",
            dev_token,
            {"content": "Redis-장애중-수정완료"},
        )
        assert st == 200
        st, _ = _api(
            BACKEND_B_URL,
            "DELETE",
            f"/api/channels/{pub_cid}/messages/{outage_del_target['id']}",
            dev_token,
        )
        assert st == 200
        st, _ = _api(
            BACKEND_B_URL,
            "PUT",
            f"/api/channels/{pub_cid}/messages/{outage_edit_target['id']}/reactions",
            dev_token,
            {"emoji": "🎉"},
        )
        assert st == 200
        st, _ = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages/{outage_edit_target['id']}/replies",
            dev_token,
            {"content": "Redis-장애중-스레드답글"},
        )
        assert st == 201
        st, _ = _api(
            BACKEND_B_URL,
            "POST",
            f"/api/issues/{issue_id}/comments",
            dev_token,
            {
                "content": "@홍길동 Redis 장애 중 멘션 알림 테스트",
                "is_internal": False,
                "mentions": [{"target_type": "USER", "target_id": 3}],
            },
        )
        assert st == 201
        st, _ = _api(
            BACKEND_A_URL,
            "DELETE",
            f"/api/channels/{priv_cid}/members/3",
            admin_token,
        )
        assert st == 200

        # 3) Redis 컨테이너 재기동 (브라우저 새로고침 절대 수행하지 않음!)
        subprocess.run(["docker", "start", redis_container], check=True, stdout=subprocess.DEVNULL)

        # 4) 새로고침 없이 홍길동 브라우저에서 모든 누락 상태가 자동 복구되는지 검증!
        await b_a.wait_for(
            """(() => {
              const el = document.querySelector('.header-user-name-with-presence [data-presence-status]');
              return el && el.getAttribute('data-presence-status') === 'ONLINE';
            })()""",
            timeout=15.0,
            desc="Hong Presence recovers to ONLINE without refresh",
        )
        await b_a.wait_for(
            f"""(() => {{
              const text = document.body.innerText;
              const hasNew = text.includes('Redis-장애중-저장된-신규메시지');
              const hasEdited = text.includes('Redis-장애중-수정완료');
              const goneDeletedOrig = !text.includes('장애-전-삭제대상-원본');
              const hasReaction = document.querySelector('[aria-label="🎉 리액션 1개"]') !== null;
              const hasReplyCount = text.includes('답글 1개');
              const hasNotifBadge = document.querySelector('.notification-badge') !== null;
              const kickedChannelRemoved = !text.includes({json.dumps(priv_ch['name'])});
              return hasNew && hasEdited && goneDeletedOrig && hasReaction && hasReplyCount && hasNotifBadge && kickedChannelRemoved;
            }})()""",
            timeout=15.0,
            desc="All missed chat, edit, delete, reaction, thread, notification, and kick states recover WITHOUT page reload",
        )
        print("[PASS] Scenario D — Redis outage & NO-REFRESH auto-recovery (chat, edit, delete, reaction, thread, notification, presence, kick)")

        # =====================================================================
        # Scenario E — 인증 및 계정 격리 + 직접 API 권한 검증
        # =====================================================================
        # 1) 홍길동 로그아웃 후 같은 브라우저에서 김개발 로그인 -> 이전 사용자 비공개 정보 미노출
        await ui_logout(b_a)
        await ui_login_at(b_a, FRONTEND_A_URL, "developer@relay.local", "password123")
        await b_a.goto(f"{FRONTEND_A_URL}/chat")
        await b_a.wait_for(
            "document.querySelector('.main-header').innerText.includes('김개발')",
            desc="Switched account header shows 김개발",
        )
        leaked_priv = await b_a.eval(
            f"document.body.innerText.includes({json.dumps(priv_ch['name'])})"
        )
        assert not leaked_priv, "Previous user's private channel leaked after account switch!"

        # 2) 만료·위조 JWT 401 차단 및 타인 user_id 위조 403 차단
        expired_token = create_access_token("3", expires_delta=timedelta(seconds=-10))
        st_exp, _ = _api(BACKEND_A_URL, "GET", "/api/auth/me", expired_token)
        assert st_exp == 401
        st_forged, _ = _api(BACKEND_A_URL, "GET", "/api/auth/me", "invalid.jwt.token")
        assert st_forged == 401
        st_spoof, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_cid}/messages",
            emp_token,
            {"content": "위조 시도", "sender_id": 1},
        )
        assert st_spoof == 403

        # 3) 브라우저 콘솔 미처리 예외 0건 확인
        assert len(b_a.page_exceptions) == 0, f"Browser A unhandled exceptions: {b_a.page_exceptions}"
        assert len(b_b.page_exceptions) == 0, f"Browser B unhandled exceptions: {b_b.page_exceptions}"
        print("[PASS] Scenario E — Auth & account isolation (logout, switch, expired/forged JWT, spoof block, 0 console exceptions)")
        print("ALL COLLABORATION INTEGRATION E2E SCENARIOS PASSED!")

    finally:
        await b_a.close()
        await b_b.close()
        for proc in (frontend_a, frontend_b, backend_a, backend_b):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

        subprocess.run(
            ["docker", "rm", "-f", redis_container],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # 테스트 생성 DB 데이터만 정밀 정리 + 기존 연차 잔액 & last_seen_at 복원
        with SessionLocal() as db:
            if created_channel_ids:
                db.execute(
                    sa.text(
                        "UPDATE channel_members SET last_read_message_id = NULL "
                        "WHERE channel_id = ANY(:cids)"
                    ),
                    {"cids": created_channel_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM message_reactions WHERE message_id IN "
                        "(SELECT id FROM messages WHERE channel_id = ANY(:cids))"
                    ),
                    {"cids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM messages WHERE channel_id = ANY(:cids)"),
                    {"cids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channel_members WHERE channel_id = ANY(:cids)"),
                    {"cids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channels WHERE id = ANY(:cids)"),
                    {"cids": created_channel_ids},
                )
            if created_issue_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM notifications WHERE entity_type = 'ISSUE' "
                        "AND entity_id = ANY(:iids)"
                    ),
                    {"iids": created_issue_ids},
                )
                db.execute(
                    sa.text("DELETE FROM issue_histories WHERE issue_id = ANY(:iids)"),
                    {"iids": created_issue_ids},
                )
                db.execute(
                    sa.text("DELETE FROM issue_comments WHERE issue_id = ANY(:iids)"),
                    {"iids": created_issue_ids},
                )
                db.execute(
                    sa.text("DELETE FROM issues WHERE id = ANY(:iids)"),
                    {"iids": created_issue_ids},
                )
            if created_leave_ids:
                db.execute(
                    sa.text("DELETE FROM leave_requests WHERE id = ANY(:lids)"),
                    {"lids": created_leave_ids},
                )
            if created_doc_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM approval_histories WHERE approval_document_id = ANY(:dids)"
                    ),
                    {"dids": created_doc_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM approval_lines WHERE approval_document_id = ANY(:dids)"
                    ),
                    {"dids": created_doc_ids},
                )
                db.execute(
                    sa.text("DELETE FROM approval_documents WHERE id = ANY(:dids)"),
                    {"dids": created_doc_ids},
                )
            if created_temp_balance_id is not None:
                db.execute(
                    sa.text("DELETE FROM leave_balances WHERE id = :bid"),
                    {"bid": created_temp_balance_id},
                )
            for bid, (used, rem) in original_balances.items():
                db.execute(
                    sa.text(
                        "UPDATE leave_balances SET used_days = :u, remaining_days = :r "
                        "WHERE id = :bid"
                    ),
                    {"u": used, "r": rem, "bid": bid},
                )
            for uid, ts in original_last_seen.items():
                db.execute(
                    sa.text("UPDATE users SET last_seen_at = :ts WHERE id = :uid"),
                    {"ts": ts, "uid": uid},
                )
            db.commit()


if __name__ == "__main__":
    asyncio.run(run_collaboration_integration_e2e())
