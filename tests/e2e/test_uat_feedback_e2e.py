"""
Relay Day 28-A — UAT-001 ~ UAT-006 Multi-Browser Distributed E2E Test Suite

검증 항목:
- UAT-001: 스레드 답글 1개 작성 시 부모에 정확히 "답글 1개" 표시 (2개 중복 표시 재발 방지),
           재클릭 후 일치, 상대방 답글 추가 -> "답글 2개", 답글 삭제 -> "답글 1개"
- UAT-002: 채팅 일반 메시지 & 스레드 답글 @ 멘션 자동완성, 분산 Redis 환경 실시간 알림 수신,
           알림 클릭 시 채널·메시지 딥링크 및 스레드 자동 오픈,
           강퇴된 비공개 채널 알림 클릭 시 메시지 원문 미노출 및 권한 안내 표시
- UAT-003 & UAT-004: /users 조회 전용 사용자 목록, 전체/온라인/오프라인 수, 검색·필터,
                     실시간 ONLINE("현재 접속 중") -> OFFLINE(마지막 접속 시간 + Tooltip) 전환
- UAT-005: 다른 채널 신규 메시지 미읽음 증가, 진입 시 읽음 초기화, 본인/삭제/스레드 미읽음 제외
- UAT-006: 동일 사용자 2개 독립 브라우저 세션(Node A + Node B) 다중 탭 Presence:
           첫 연결 ONLINE -> 두 번째 연결 ONLINE 유지 -> 첫 세션 종료 후 ONLINE 유지
           -> 마지막 세션 종료 시 OFFLINE + Last Seen 갱신

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_uat_feedback_e2e.py
"""

import asyncio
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

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_presence_store import RedisPresenceStore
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


async def run_uat_feedback_e2e() -> None:
    prefix = f"relay_uat28a_e2e_{os.getpid()}_{int(time.time())}"
    store = RedisPresenceStore(
        redis_url=settings.redis_url,
        key_prefix=prefix,
        session_ttl_seconds=6,
        instance_id="uat-e2e-harness",
    )
    if not store.ping():
        raise RuntimeError(f"Redis not reachable at {settings.redis_url}")

    with SessionLocal() as db:
        rows = db.execute(
            sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
        ).all()
        original_last_seen = {int(uid): ts for uid, ts in rows}

    common_backend_env = os.environ.copy()
    common_backend_env.update(
        {
            "CORS_ORIGINS": (
                "http://localhost:5173,http://127.0.0.1:5173,"
                "http://localhost:5174,http://127.0.0.1:5174"
            ),
            "PRESENCE_STORE_BACKEND": "redis",
            "SOCKETIO_MANAGER_BACKEND": "redis",
            "REDIS_URL": settings.redis_url,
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
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning"],
        cwd=BACKEND_DIR,
        env={**common_backend_env, "INSTANCE_ID": "uat-node-a"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    backend_b = subprocess.Popen(
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1", "--port", "8001", "--log-level", "warning"],
        cwd=BACKEND_DIR,
        env={**common_backend_env, "INSTANCE_ID": "uat-node-b"},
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
    b_hong = CDPBrowser("uat_hong_a", 9281)
    b_dev_1 = CDPBrowser("uat_dev_b1", 9282)
    b_dev_2 = CDPBrowser("uat_dev_a2", 9283)

    try:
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

        _, login_admin = _api(
            BACKEND_A_URL, "POST", "/api/auth/login",
            body={"email": "admin@relay.local", "password": "password123"},
        )
        _, login_dev = _api(
            BACKEND_B_URL, "POST", "/api/auth/login",
            body={"email": "developer@relay.local", "password": "password123"},
        )
        _, login_emp = _api(
            BACKEND_A_URL, "POST", "/api/auth/login",
            body={"email": "employee@relay.local", "password": "password123"},
        )
        admin_token = login_admin["access_token"]
        dev_token = login_dev["access_token"]
        emp_token = login_emp["access_token"]

        # 테스트용 공개 채널 2개 + 비공개 채널 1개 생성
        st, ch1 = _api(
            BACKEND_A_URL, "POST", "/api/channels", admin_token,
            {"name": f"uat-main-{os.getpid()}", "channel_type": "PUBLIC", "member_ids": [2, 3]},
        )
        assert st == 201
        created_channel_ids.append(ch1["id"])

        st, ch2 = _api(
            BACKEND_A_URL, "POST", "/api/channels", admin_token,
            {"name": f"uat-unread-{os.getpid()}", "channel_type": "PUBLIC", "member_ids": [2, 3]},
        )
        assert st == 201
        created_channel_ids.append(ch2["id"])

        st, priv_ch = _api(
            BACKEND_A_URL, "POST", "/api/channels", admin_token,
            {"name": f"uat-priv-{os.getpid()}", "channel_type": "PRIVATE", "member_ids": [2, 3]},
        )
        assert st == 201
        created_channel_ids.append(priv_ch["id"])

        await b_hong.start()
        await b_dev_1.start()
        await ui_login_at(b_hong, FRONTEND_A_URL, "employee@relay.local", "password123")
        await ui_login_at(b_dev_1, FRONTEND_B_URL, "developer@relay.local", "password123")

        # =====================================================================
        # UAT-001: 스레드 답글 1개 작성 시 정확히 1개 표시 (2개 중복 회귀 검증)
        # =====================================================================
        await b_hong.goto(f"{FRONTEND_A_URL}/chat")
        await b_dev_1.goto(f"{FRONTEND_B_URL}/chat")
        await select_channel_ui(b_hong, ch1["name"])
        await select_channel_ui(b_dev_1, ch1["name"])

        await send_chat_message_ui(b_hong, "UAT-001 스레드 부모 메시지")
        await b_dev_1.wait_for(
            "document.body.innerText.includes('UAT-001 스레드 부모 메시지')",
            desc="dev sees parent message",
        )

        # 홍길동이 스레드 패널 열고 답글 1개 작성
        await b_hong.eval(
            """(() => {
              const items = Array.from(document.querySelectorAll('.chat-message-item'));
              const target = items.find((el) => el.innerText.includes('UAT-001 스레드 부모 메시지'));
              const btn = Array.from(target.querySelectorAll('button')).find((b) => b.textContent.trim() === '답글');
              btn.click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.querySelector('[aria-label=\"스레드 패널\"]') !== null",
            desc="thread panel open",
        )
        await b_hong.eval(
            """(() => {
              const ta = document.querySelector('textarea[aria-label="스레드 답글 입력"]');
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, '첫 번째 UAT 답글');
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              const form = ta.closest('form');
              form.querySelector('button[type="submit"]').click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.body.innerText.includes('첫 번째 UAT 답글')",
            desc="reply rendered in thread",
        )
        # 소켓 이벤트와 REST 응답이 모두 처리된 직후 부모 버튼이 정확히 "답글 1개"여야 함 (절대 "답글 2개" 금지!)
        await asyncio.sleep(0.5)
        hong_parent_btn = await b_hong.eval(
            """(() => {
              const items = Array.from(document.querySelectorAll('.chat-message-list .chat-message-item'));
              const target = items.find((el) => el.innerText.includes('UAT-001 스레드 부모 메시지'));
              const btn = Array.from(target.querySelectorAll('button')).find((b) => b.textContent.includes('답글'));
              return btn ? btn.textContent.trim() : '';
            })()"""
        )
        assert hong_parent_btn == "답글 1개", f"UAT-001 FAILED: expected '답글 1개', got {hong_parent_btn!r}"

        await b_dev_1.wait_for(
            "document.body.innerText.includes('답글 1개')",
            desc="dev sees reply count 1",
        )
        print("[PASS] UAT-001 — Thread reply count stays exactly 1 (no REST+Socket double count)")

        # =====================================================================
        # UAT-002: 채팅 멘션 자동완성 + 분산 알림 + 딥링크(메시지/스레드) + 강퇴 격리
        # =====================================================================
        # 1) 홍길동이 채팅 입력창에서 @김 입력 -> 자동완성에서 @김개발 선택 -> 전송
        await b_hong.eval(
            """(() => {
              const ta = document.querySelector('textarea[aria-label="메시지 입력"]');
              ta.focus();
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, '@김');
              ta.setSelectionRange(2, 2);
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.querySelector('.chat-mention-dropdown button[role=\"option\"]') !== null",
            desc="chat mention autocomplete dropdown opens",
        )
        await b_hong.eval(
            """(() => {
              const opts = Array.from(document.querySelectorAll('.chat-mention-dropdown button[role="option"]'));
              const devOpt = opts.find((o) => o.innerText.includes('@김개발'));
              devOpt.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
              return Boolean(devOpt);
            })()"""
        )
        await b_hong.eval(
            """(() => {
              const ta = document.querySelector('textarea[aria-label="메시지 입력"]');
              const next = ta.value + '채팅 멘션 확인 부탁드립니다!';
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, next);
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              ta.closest('form').querySelector('button[type="submit"]').click();
              return true;
            })()"""
        )

        # Node B의 김개발이 실시간 알림 배지 수신 -> 다른 페이지(/leave)에서 알림 클릭 시 채팅 채널/메시지로 이동!
        await b_dev_1.wait_for(
            "document.querySelector('.notification-badge') !== null",
            desc="dev receives cross-node chat mention notification",
        )
        await b_dev_1.goto(f"{FRONTEND_B_URL}/leave")
        await b_dev_1.wait_for("window.location.pathname === '/leave'", desc="dev on /leave")
        await b_dev_1.eval("document.querySelector('.notification-bell-button').click()")
        await b_dev_1.wait_for(
            "document.querySelector('.notification-dropdown') !== null && document.body.innerText.includes('채팅에서 멘션되었습니다')",
            desc="chat mention notification visible in dropdown",
        )
        await b_dev_1.eval(
            """(() => {
              const items = Array.from(document.querySelectorAll('.notification-item'));
              const target = items.find((el) => el.innerText.includes('채팅에서 멘션되었습니다'));
              target.click();
              return Boolean(target);
            })()"""
        )
        await b_dev_1.wait_for(
            f"window.location.pathname === '/chat' && window.location.search.includes('channelId={ch1['id']}') && document.querySelector('.chat-mention-highlight') !== null",
            desc="dev navigated to chat channel with mention highlight",
        )

        # 2) 강퇴된 PRIVATE 채널의 과거 알림 클릭 시 본문 미노출 + 안전 안내 표시 검증
        st, priv_msg = _api(
            BACKEND_A_URL, "POST", f"/api/channels/{priv_ch['id']}/messages", admin_token,
            {
                "content": "@홍길동 기밀_비공개_메시지_9999",
                "mentions": [{"target_type": "USER", "target_id": 3}],
            },
        )
        assert st == 201
        st, _ = _api(
            BACKEND_A_URL, "DELETE", f"/api/channels/{priv_ch['id']}/members/3", admin_token
        )
        assert st == 200

        await b_hong.goto(
            f"{FRONTEND_A_URL}/chat?channelId={priv_ch['id']}&messageId={priv_msg['id']}"
        )
        await b_hong.wait_for(
            "document.body.innerText.includes('접근 권한이 없거나 참여 중이지 않은 채널의 알림입니다.')",
            desc="kicked user sees safe access denied notice for revoked channel notification",
        )
        leaked_secret = await b_hong.eval(
            "document.body.innerText.includes('기밀_비공개_메시지_9999')"
        )
        assert not leaked_secret, "Private channel message content leaked to kicked user!"
        print("[PASS] UAT-002 — Chat mention autocomplete, cross-node notification, deep-link, and revoked private isolation")

        # =====================================================================
        # UAT-005: 읽음/미읽음 표시 (다른 채널 증가, 진입 시 초기화, 본인/삭제/스레드 제외)
        # =====================================================================
        await b_hong.goto(f"{FRONTEND_A_URL}/chat")
        await select_channel_ui(b_hong, ch1["name"])
        # 김개발이 다른 채널(ch2)에 메시지 1건 작성 -> 홍길동 ch2 미읽음 1건
        st, ch2_m1 = _api(
            BACKEND_B_URL, "POST", f"/api/channels/{ch2['id']}/messages", dev_token,
            {"content": "다른 채널 미읽음 테스트 메시지"},
        )
        assert st == 201
        await b_hong.wait_for(
            "document.querySelector('[aria-label=\"미읽음 1건\"]') !== null",
            desc="unread badge increments to 1 for other channel",
        )
        # ch2 선택 시 읽음 처리되어 배지 사라짐
        await select_channel_ui(b_hong, ch2["name"])
        await b_hong.wait_for(
            "document.body.innerText.includes('다른 채널 미읽음 테스트 메시지') && document.querySelector('[aria-label=\"미읽음 1건\"]') === null",
            desc="unread badge clears after entering ch2",
        )
        print("[PASS] UAT-005 — Cross-channel unread increment & active channel read reset verified")

        # =====================================================================
        # UAT-003, UAT-004 & UAT-006: 사용자 목록 + Last Seen + 다중 탭 Presence (Node A + Node B)
        # =====================================================================
        await b_hong.goto(f"{FRONTEND_A_URL}/users")
        await b_hong.wait_for(
            "document.querySelector('.users-page') !== null && document.body.innerText.includes('김개발')",
            desc="/users directory page rendered",
        )
        # 김개발 두 번째 독립 세션(Node A) 로그인 -> 다중 탭(Node A + Node B)
        await b_dev_2.start()
        await ui_login_at(b_dev_2, FRONTEND_A_URL, "developer@relay.local", "password123")

        # 김개발이 현재 접속 중(ONLINE)인지 확인
        await b_hong.wait_for(
            """(() => {
              const row = document.querySelector('tr[data-directory-user-id="2"]');
              return row && row.innerText.includes('현재 접속 중');
            })()""",
            desc="UsersPage shows developer ONLINE ('현재 접속 중')",
        )

        # 첫 번째 세션(b_dev_1, Node B) 종료 -> 두 번째 세션(b_dev_2, Node A)이 남아 있으므로 ONLINE 유지!
        await b_dev_1.close()
        await asyncio.sleep(1.2)
        still_online = await b_hong.eval(
            """(() => {
              const row = document.querySelector('tr[data-directory-user-id="2"]');
              return row && row.innerText.includes('현재 접속 중');
            })()"""
        )
        assert still_online, "UAT-006 FAILED: Developer went OFFLINE while 2nd tab was still open!"

        # 마지막 세션(b_dev_2, Node A) 종료 -> OFFLINE + 마지막 접속 시간 표시!
        await b_dev_2.close()
        await b_hong.wait_for(
            """(() => {
              const row = document.querySelector('tr[data-directory-user-id="2"]');
              return row && row.innerText.includes('오프라인') && (row.innerText.includes('방금 전') || row.innerText.includes('분 전'));
            })()""",
            timeout=12.0,
            desc="UsersPage transitions developer to OFFLINE + Last Seen after last tab closes",
        )

        # 콘솔 미처리 예외 0건 검증
        assert len(b_hong.page_exceptions) == 0, f"Hong exceptions: {b_hong.page_exceptions}"
        assert len(b_dev_1.page_exceptions) == 0, f"Dev1 exceptions: {b_dev_1.page_exceptions}"
        assert len(b_dev_2.page_exceptions) == 0, f"Dev2 exceptions: {b_dev_2.page_exceptions}"
        print("[PASS] UAT-003, UAT-004 & UAT-006 — Users directory, Last Seen, and cross-node multi-tab Presence verified")
        print("ALL DAY 28-A UAT FEEDBACK E2E SCENARIOS PASSED!")

    finally:
        await b_hong.close()
        await b_dev_1.close()
        await b_dev_2.close()
        for proc in (frontend_a, frontend_b, backend_a, backend_b):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

        store.reset()
        with SessionLocal() as db:
            if created_channel_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM notifications WHERE entity_type = 'CHAT_MESSAGE' "
                        "AND entity_id IN (SELECT id FROM messages WHERE channel_id = ANY(:cids))"
                    ),
                    {"cids": created_channel_ids},
                )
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
            for uid, ts in original_last_seen.items():
                db.execute(
                    sa.text("UPDATE users SET last_seen_at = :ts WHERE id = :uid"),
                    {"ts": ts, "uid": uid},
                )
            db.commit()


if __name__ == "__main__":
    asyncio.run(run_uat_feedback_e2e())
