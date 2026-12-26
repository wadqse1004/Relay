"""
Relay Day 26 — Multi-Browser User Presence E2E Test Suite
(Basic ONLINE/OFFLINE + Last Seen, Multi-Session, Network Disconnect & Reconnect, Coexistence)

실행 전 요구사항:
- PostgreSQL `Relay` 컨테이너 실행 중
- Google Chrome 설치 (macOS 기본 경로 또는 CHROME_BIN 환경변수)
- Backend 가상환경(`backend/.venv`) 및 Frontend 의존성(`frontend/node_modules`) 설치 완료

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_presence_e2e.py
"""

import asyncio
from datetime import datetime
import json
import os
import subprocess
import sys
import time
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
from test_realtime_chat_e2e import (
    BACKEND_URL,
    CDPBrowser,
    FRONTEND_URL,
    _api_json,
    select_channel_ui,
    send_chat_message_ui,
    ui_login,
)


async def ui_logout(browser: CDPBrowser) -> None:
    await browser.eval(
        """(() => {
          const btn = Array.from(document.querySelectorAll('.main-header button')).find(b => b.textContent.includes('로그아웃'));
          btn.click();
          return true;
        })()"""
    )
    await browser.wait_for("window.location.pathname === '/login'", desc="redirected to /login")


async def run_presence_e2e() -> None:
    with SessionLocal() as db:
        rows = db.execute(
            sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
        ).all()
        original_last_seen = {int(uid): ts for uid, ts in rows}

    # 네트워크 단절 시 실제 Socket.IO heartbeat timeout 감지를 빠르게 검증하기 위해 ping 주기 단축
    backend_env = os.environ.copy()
    backend_env["SOCKETIO_PING_INTERVAL"] = "3"
    backend_env["SOCKETIO_PING_TIMEOUT"] = "3"

    backend_proc = subprocess.Popen(
        [
            os.path.join(BACKEND_DIR, ".venv", "bin", "uvicorn"),
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
            "--log-level",
            "warning",
        ],
        cwd=BACKEND_DIR,
        env=backend_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_proc = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1"],
        cwd=FRONTEND_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    created_channel_ids: list[int] = []
    created_issue_ids: list[int] = []
    b_hong = CDPBrowser("hong_pres", 9251)
    b_dev1 = CDPBrowser("dev1_pres", 9252)
    b_dev2 = CDPBrowser("dev2_pres", 9253)

    try:
        for url in (f"{BACKEND_URL}/health", FRONTEND_URL):
            deadline = time.time() + 15.0
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(url, timeout=1) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(0.2)
            else:
                raise RuntimeError(f"Server not ready: {url}")

        await asyncio.gather(b_hong.start(), b_dev1.start(), b_dev2.start())
        print("[SETUP] Backend (ping=3s), Frontend, and 3 Headless Chrome browsers ready")

        suffix = datetime.now().strftime("%H%M%S")
        hong_token = create_access_token(subject="3")
        ch_name = f"pres-ch-{suffix}"

        _, ch = _api_json(
            "POST",
            "/api/channels",
            hong_token,
            {
                "name": ch_name,
                "description": "Day 26 Presence 검증 채널",
                "channel_type": "PRIVATE",
                "member_ids": [2],
            },
        )
        created_channel_ids.append(ch["id"])

        # === Scenario A: Basic ONLINE / OFFLINE + Last Seen ===
        await ui_login(b_hong, "employee@relay.local", "password123")
        await b_hong.goto(f"{FRONTEND_URL}/chat")
        await b_hong.wait_for(
            "document.querySelector('.chat-connection-status.connected') !== null",
            desc="hong connected",
        )
        # Header shows Hong's own ONLINE indicator
        await b_hong.wait_for(
            "document.querySelector('.main-header .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            desc="hong header presence ONLINE",
        )

        await select_channel_ui(b_hong, ch_name)
        await b_hong.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('멤버'));
              btn.click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'OFFLINE'",
            desc="dev initially OFFLINE in Hong member panel",
        )

        # User 2 logs in -> Hong sees Dev ONLINE in Member Panel!
        await ui_login(b_dev1, "developer@relay.local", "password123")
        await b_dev1.goto(f"{FRONTEND_URL}/chat")
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            desc="dev transitions to ONLINE",
        )

        # User 2 logs out -> Hong sees Dev OFFLINE + Last Seen!
        await ui_logout(b_dev1)
        await b_hong.wait_for(
            """(() => {
              const row = document.querySelector('.chat-member-row[data-member-user-id="2"]');
              const status = row?.querySelector('.presence-indicator')?.dataset.presenceStatus;
              const lastSeen = row?.querySelector('.presence-last-seen')?.textContent || '';
              return status === 'OFFLINE' && lastSeen.includes('마지막 접속:');
            })()""",
            desc="dev transitions to OFFLINE with Last Seen",
        )
        print("[Scenario A] Basic ONLINE/OFFLINE + Last Seen PASS")

        # === Scenario B: Multi-Session ===
        await ui_login(b_dev1, "developer@relay.local", "password123")
        await ui_login(b_dev2, "developer@relay.local", "password123")
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            desc="dev ONLINE with 2 sessions",
        )

        # Logout first session -> Dev MUST remain ONLINE!
        await ui_logout(b_dev1)
        await asyncio.sleep(0.7)
        still_online = await b_hong.eval(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'"
        )
        assert still_online, "Dev became OFFLINE while 2nd session was still active!"

        # Logout last session -> Dev transitions to OFFLINE!
        await ui_logout(b_dev2)
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'OFFLINE'",
            desc="dev OFFLINE after last session closes",
        )
        print("[Scenario B] Multi-session ONLINE retention & last-session OFFLINE PASS")

        # === Scenario C: Network Disconnect & Reconnect ===
        await ui_login(b_dev1, "developer@relay.local", "password123")
        await b_dev1.goto(f"{FRONTEND_URL}/chat")
        await select_channel_ui(b_dev1, ch_name)
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            desc="dev ONLINE before network drop",
        )

        # Emulate abrupt network drop on Dev -> server detects via heartbeat timeout & marks OFFLINE
        await b_dev1.set_offline(True)
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'OFFLINE'",
            timeout=15.0,
            desc="server detects dev network drop -> OFFLINE",
        )

        # Restore network -> Dev reconnects and becomes ONLINE again!
        await b_dev1.set_offline(False)
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            timeout=15.0,
            desc="dev reconnects -> ONLINE",
        )
        # Verify REST session consistency
        _, dev_pres = _api_json("GET", "/api/presence/2", hong_token)
        assert dev_pres["status"] == "ONLINE", f"Expected REST ONLINE, got {dev_pres}"
        print("[Scenario C] Abrupt network drop detection & reconnect recovery PASS")

        # === Scenario D: Coexistence (Chat + Edit + Thread + Reaction + Notification + Kick + Theme) ===
        # Close member panel on Hong so message + thread panel have clean room
        msg_text = f"Presence 공존 메시지 {suffix}"
        await send_chat_message_ui(b_dev1, msg_text)
        await b_hong.wait_for(
            f"Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(msg_text)})",
            desc="hong receives chat msg while presence active",
        )
        # Verify sender presence dot renders inside MessageItem!
        sender_online = await b_hong.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(msg_text)});
              const art = el?.closest('article');
              return art?.querySelector('.chat-message-sender .presence-indicator')?.dataset.presenceStatus === 'ONLINE';
            }})()"""
        )
        assert sender_online, "MessageItem did not render sender ONLINE indicator!"

        # Edit message + add reaction + reply via API and verify realtime delivery on Hong
        _, list_res = _api_json("GET", f"/api/channels/{ch['id']}/messages", hong_token)
        msg_id = list_res["items"][-1]["id"]
        dev_token = create_access_token(subject="2")
        edited_text = f"Presence 공존 수정됨 {suffix}"
        _api_json("PATCH", f"/api/channels/{ch['id']}/messages/{msg_id}", dev_token, {"content": edited_text})
        _api_json("PUT", f"/api/channels/{ch['id']}/messages/{msg_id}/reactions", dev_token, {"emoji": "👍"})
        _api_json("POST", f"/api/channels/{ch['id']}/messages/{msg_id}/replies", dev_token, {"content": "공존 답글"})

        await b_hong.wait_for(
            f"""(() => {{
              const hasEdited = Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(edited_text)});
              const hasReact = document.querySelector('button[aria-label="👍 리액션 1개"]') !== null;
              const hasReply = Array.from(document.querySelectorAll('.chat-message-list button')).some(b => b.textContent === '답글 1개');
              return hasEdited && hasReact && hasReply;
            }})()""",
            desc="edit + reaction + reply reflected realtime on Hong",
        )

        # Realtime NotificationBell mention on shared socket
        _, issue = _api_json(
            "POST",
            "/api/issues",
            hong_token,
            {
                "application_id": 1,
                "issue_type": "FEATURE",
                "priority": "MEDIUM",
                "title": f"Day26 Presence 공존 알림 {suffix}",
                "description": "Presence 활성 상태에서 실시간 알림 공존 검증",
            },
        )
        created_issue_ids.append(issue["id"])
        _api_json(
            "POST",
            f"/api/issues/{issue['id']}/comments",
            hong_token,
            {
                "content": "@김개발 Presence 공존 알림 확인",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        await b_dev1.wait_for(
            "document.querySelector('.notification-badge') !== null && Number(document.querySelector('.notification-badge').textContent) >= 1",
            desc="dev receives realtime NotificationBell alongside Presence",
        )

        # Kick Dev -> Dev loses channel access while Presence stays intact
        _api_json("DELETE", f"/api/channels/{ch['id']}/members/2", hong_token)
        await b_dev1.wait_for(
            "document.querySelector('.chat-banner-notice') !== null",
            desc="dev notified of channel kick",
        )

        # Dark / Light mode toggle + logout + 0 console exceptions
        await b_hong.eval("(document.querySelector('.relay-login-theme').click(), true)")
        await b_hong.wait_for("document.documentElement.dataset.theme === 'dark'", desc="dark mode")
        await b_hong.eval("(document.querySelector('.relay-login-theme').click(), true)")
        await b_hong.wait_for("document.documentElement.dataset.theme === 'light'", desc="light mode")

        await ui_logout(b_dev1)
        await ui_logout(b_hong)

        for b in (b_hong, b_dev1, b_dev2):
            assert not b.page_exceptions, f"[{b.name}] Unhandled console exceptions: {b.page_exceptions}"

        print("[Scenario D] Chat + Edit + Thread + Reaction + Notification + Kick + Theme + 0 exceptions PASS")
        print("ALL DAY 26 PRESENCE E2E SCENARIOS PASSED!")
    finally:
        await asyncio.gather(b_hong.close(), b_dev1.close(), b_dev2.close())
        frontend_proc.terminate()
        backend_proc.terminate()
        try:
            frontend_proc.wait(timeout=5)
        except Exception:
            frontend_proc.kill()
        try:
            backend_proc.wait(timeout=5)
        except Exception:
            backend_proc.kill()

        with SessionLocal() as db:
            for uid, orig_ts in original_last_seen.items():
                db.execute(
                    sa.text("UPDATE users SET last_seen_at = :ts WHERE id = :uid"),
                    {"ts": orig_ts, "uid": uid},
                )
            if created_channel_ids:
                db.execute(
                    sa.text(
                        "UPDATE channel_members SET last_read_message_id = NULL "
                        "WHERE channel_id = ANY(:ids)"
                    ),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM message_reactions "
                        "WHERE message_id IN (SELECT id FROM messages WHERE channel_id = ANY(:ids))"
                    ),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM messages WHERE channel_id = ANY(:ids)"),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channel_members WHERE channel_id = ANY(:ids)"),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channels WHERE id = ANY(:ids)"),
                    {"ids": created_channel_ids},
                )
            if created_issue_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM notifications "
                        "WHERE entity_type = 'ISSUE' AND entity_id = ANY(:ids)"
                    ),
                    {"ids": created_issue_ids},
                )
                db.execute(
                    sa.text("DELETE FROM issue_comments WHERE issue_id = ANY(:ids)"),
                    {"ids": created_issue_ids},
                )
                db.execute(
                    sa.text("DELETE FROM issue_histories WHERE issue_id = ANY(:ids)"),
                    {"ids": created_issue_ids},
                )
                db.execute(
                    sa.text("DELETE FROM issues WHERE id = ANY(:ids)"),
                    {"ids": created_issue_ids},
                )
            db.commit()


if __name__ == "__main__":
    asyncio.run(run_presence_e2e())
