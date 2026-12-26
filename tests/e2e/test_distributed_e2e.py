"""
Relay Day 27 — Multi-Instance Distributed E2E Test Suite
(2 Independent Backend Processes + 2 Frontend Dev Servers + 2 Independent Headless Chrome Browsers
 sharing PostgreSQL `Relay` + Redis `Relay-Redis`)

실행 전 요구사항:
- PostgreSQL `Relay` 컨테이너 실행 중
- Redis `Relay-Redis` 컨테이너 실행 중 (`docker compose -f docker-compose.redis.yml up -d`)
- Google Chrome 설치

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_distributed_e2e.py
"""

import asyncio
from datetime import datetime
import json
import os
import signal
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

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_presence_store import RedisPresenceStore
from app.core.security import create_access_token
from test_realtime_chat_e2e import (
    CDPBrowser,
    select_channel_ui,
    send_chat_message_ui,
)

BACKEND_A_URL = "http://127.0.0.1:8000"
BACKEND_B_URL = "http://127.0.0.1:8001"
FRONTEND_A_URL = "http://localhost:5173"
FRONTEND_B_URL = "http://localhost:5174"


def _api(base_url: str, method: str, path: str, token: str, body: dict | None = None):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url}{path}", data=data, headers=headers, method=method
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else None


async def ui_login_at(browser: CDPBrowser, frontend_url: str, email: str, password: str) -> None:
    await browser.goto(f"{frontend_url}/login")
    await browser.wait_for(
        "document.querySelector('form.login-form') !== null", desc="login form"
    )
    await browser.eval(
        f"""(() => {{
          const inputs = document.querySelectorAll('form.login-form input');
          const setVal = (el, val) => {{
            Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(el, val);
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
          }};
          setVal(inputs[0], {json.dumps(email)});
          setVal(inputs[1], {json.dumps(password)});
          document.querySelector('form.login-form button[type="submit"]').click();
          return true;
        }})()"""
    )
    await browser.wait_for(
        "window.location.pathname === '/' && document.querySelector('.main-header') !== null",
        desc=f"logged in as {email} at {frontend_url}",
    )


async def run_distributed_e2e() -> None:
    prefix = f"relay_dist_e2e_{os.getpid()}_{int(time.time())}"
    store = RedisPresenceStore(
        redis_url=settings.redis_url,
        key_prefix=prefix,
        session_ttl_seconds=5,
        instance_id="e2e-harness",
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
            "CORS_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
            "PRESENCE_STORE_BACKEND": "redis",
            "SOCKETIO_MANAGER_BACKEND": "redis",
            "REDIS_URL": settings.redis_url,
            "REDIS_KEY_PREFIX": prefix,
            "REDIS_SOCKETIO_CHANNEL": f"{prefix}:socketio",
            "PRESENCE_SESSION_TTL_SECONDS": "5",
            "PRESENCE_HEARTBEAT_INTERVAL_SECONDS": "1",
            "PRESENCE_SWEEP_INTERVAL_SECONDS": "1",
            "SOCKETIO_PING_INTERVAL": "5",
            "SOCKETIO_PING_TIMEOUT": "5",
        }
    )

    env_a = {**common_backend_env, "INSTANCE_ID": "e2e-node-a"}
    env_b = {**common_backend_env, "INSTANCE_ID": "e2e-node-b"}
    fe_env_a = {**os.environ, "VITE_API_BASE_URL": BACKEND_A_URL}
    fe_env_b = {**os.environ, "VITE_API_BASE_URL": BACKEND_B_URL}

    uvicorn_bin = os.path.join(BACKEND_DIR, ".venv", "bin", "uvicorn")
    backend_a = subprocess.Popen(
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning"],
        cwd=BACKEND_DIR,
        env=env_a,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    backend_b = subprocess.Popen(
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1", "--port", "8001", "--log-level", "warning"],
        cwd=BACKEND_DIR,
        env=env_b,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_a = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", "5173", "--host", "127.0.0.1"],
        cwd=FRONTEND_DIR,
        env=fe_env_a,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_b = subprocess.Popen(
        ["npm", "run", "dev", "--", "--port", "5174", "--host", "127.0.0.1"],
        cwd=FRONTEND_DIR,
        env=fe_env_b,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    created_channel_ids: list[int] = []
    created_issue_ids: list[int] = []
    b_hong = CDPBrowser("hong_node_a", 9261)
    b_dev = CDPBrowser("dev_node_b", 9262)

    try:
        for url in (
            f"{BACKEND_A_URL}/health",
            f"{BACKEND_B_URL}/health",
            FRONTEND_A_URL,
            FRONTEND_B_URL,
        ):
            deadline = time.time() + 15.0
            while time.time() < deadline:
                try:
                    with urllib.request.urlopen(url, timeout=1) as resp:
                        if resp.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(0.2)
            else:
                raise RuntimeError(f"Service not ready: {url}")

        await asyncio.gather(b_hong.start(), b_dev.start())
        print("[SETUP] 2 Backend processes (8000/8001), 2 Frontends (5173/5174), and 2 Chrome browsers ready")

        suffix = datetime.now().strftime("%H%M%S")
        hong_token = create_access_token(subject="3")
        dev_token = create_access_token(subject="2")
        ch_name = f"dist-e2e-{suffix}"

        _, ch = _api(
            BACKEND_A_URL,
            "POST",
            "/api/channels",
            hong_token,
            {
                "name": ch_name,
                "description": "Day 27 분산 E2E 비공개 채널",
                "channel_type": "PRIVATE",
                "member_ids": [2],
            },
        )
        created_channel_ids.append(ch["id"])

        # Login Hong on Frontend A (Backend A :8000) & Dev on Frontend B (Backend B :8001)
        await asyncio.gather(
            ui_login_at(b_hong, FRONTEND_A_URL, "employee@relay.local", "password123"),
            ui_login_at(b_dev, FRONTEND_B_URL, "developer@relay.local", "password123"),
        )
        await asyncio.gather(
            b_hong.goto(f"{FRONTEND_A_URL}/chat"),
            b_dev.goto(f"{FRONTEND_B_URL}/chat"),
        )
        for b in (b_hong, b_dev):
            await b.wait_for(
                "document.querySelector('.chat-connection-status.connected') !== null",
                desc="socket connected",
            )

        await select_channel_ui(b_hong, ch_name)
        await select_channel_ui(b_dev, ch_name)

        # 1. Cross-node Presence: Hong (Backend A) sees Dev (Backend B) ONLINE in ChannelMemberPanel!
        await b_hong.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('멤버'));
              btn.click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            desc="hong on Node A sees dev on Node B ONLINE",
        )
        print("[1] Cross-node Browser Presence (Node A <-> Node B) PASS")

        # 2. Cross-node Chat + Edit + Reaction + Thread Reply
        msg_text = f"노드A->노드B 실시간 채팅 {suffix}"
        await send_chat_message_ui(b_hong, msg_text)
        await b_dev.wait_for(
            f"Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(msg_text)})",
            desc="dev on Node B receives message from Node A",
        )

        # Dev replies via Node B -> Hong on Node A sees realtime message + reaction + thread reply
        reply_text = f"노드B->노드A 응답 {suffix}"
        await send_chat_message_ui(b_dev, reply_text)
        await b_hong.wait_for(
            f"Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(reply_text)})",
            desc="hong on Node A receives message from Node B",
        )
        _, msgs = _api(BACKEND_B_URL, "GET", f"/api/channels/{ch['id']}/messages", dev_token)
        dev_msg_id = msgs["items"][-1]["id"]
        _api(BACKEND_B_URL, "PUT", f"/api/channels/{ch['id']}/messages/{dev_msg_id}/reactions", dev_token, {"emoji": "👍"})
        _api(BACKEND_B_URL, "POST", f"/api/channels/{ch['id']}/messages/{dev_msg_id}/replies", dev_token, {"content": "노드B 스레드 답글"})
        await b_hong.wait_for(
            """(() => {
              const hasReact = document.querySelector('button[aria-label="👍 리액션 1개"]') !== null;
              const hasReply = Array.from(document.querySelectorAll('.chat-message-list button')).some(b => b.textContent === '답글 1개');
              return hasReact && hasReply;
            })()""",
            desc="hong on Node A receives reaction & thread reply from Node B",
        )
        print("[2] Cross-node Browser Chat + Reaction + Thread PASS")

        # 3. Cross-node Notification: Hong creates mention on Node A -> Dev's NotificationBell on Node B increments!
        _, issue = _api(
            BACKEND_A_URL,
            "POST",
            "/api/issues",
            hong_token,
            {
                "application_id": 1,
                "issue_type": "FEATURE",
                "priority": "MEDIUM",
                "title": f"Day27 분산 E2E 알림 {suffix}",
                "description": "Node A -> Node B 브라우저 NotificationBell 검증",
            },
        )
        created_issue_ids.append(issue["id"])
        _api(
            BACKEND_A_URL,
            "POST",
            f"/api/issues/{issue['id']}/comments",
            hong_token,
            {
                "content": "@김개발 노드간 브라우저 알림 확인",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        await b_dev.wait_for(
            "document.querySelector('.notification-badge') !== null && Number(document.querySelector('.notification-badge').textContent) >= 1",
            desc="dev on Node B receives NotificationBell badge from Node A",
        )
        print("[3] Cross-node Browser NotificationBell PASS")

        # 4. Cross-node Remote Kick Security: Hong kicks Dev on Node A -> Dev on Node B evicted & blocked!
        _api(BACKEND_A_URL, "DELETE", f"/api/channels/{ch['id']}/members/2", hong_token)
        await b_dev.wait_for(
            "document.querySelector('.chat-banner-notice') !== null",
            desc="dev on Node B sees channel removal banner",
        )
        secret_after_kick = f"강퇴후-노드A-비밀메시지-{suffix}"
        await send_chat_message_ui(b_hong, secret_after_kick)
        await asyncio.sleep(0.6)
        dev_leaked = await b_dev.eval(
            f"document.body.textContent.includes({json.dumps(secret_after_kick)})"
        )
        assert not dev_leaked, "Kicked user on Node B saw post-kick message from Node A!"
        print("[4] Cross-node Remote Kick & Private Channel Isolation PASS")

        # 5. Re-invite Dev to channel so Hong sees Dev in member panel, then SIGKILL Backend B!
        _api(BACKEND_A_URL, "POST", f"/api/channels/{ch['id']}/members", hong_token, {"user_id": 2})
        # Refresh member panel on Hong (close & reopen)
        await b_hong.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('멤버'));
              btn.click();
              return true;
            })()"""
        )
        await asyncio.sleep(0.2)
        await b_hong.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('멤버'));
              btn.click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.querySelector('.chat-member-row[data-member-user-id=\"2\"] .presence-indicator')?.dataset.presenceStatus === 'ONLINE'",
            desc="dev visible ONLINE before SIGKILL",
        )

        # SIGKILL Backend B -> Backend A sweeper marks Dev OFFLINE + Last Seen in Hong's browser!
        os.kill(backend_b.pid, signal.SIGKILL)
        backend_b.wait(timeout=5)
        await b_hong.wait_for(
            """(() => {
              const row = document.querySelector('.chat-member-row[data-member-user-id="2"]');
              const status = row?.querySelector('.presence-indicator')?.dataset.presenceStatus;
              const lastSeen = row?.querySelector('.presence-last-seen')?.textContent || '';
              return status === 'OFFLINE' && lastSeen.includes('마지막 접속:');
            })()""",
            timeout=12.0,
            desc="hong browser sees dev OFFLINE + Last Seen after Backend B SIGKILL",
        )
        print("[5] Backend B SIGKILL -> TTL Orphan Sweep -> Browser OFFLINE + Last Seen PASS")

        for b in (b_hong, b_dev):
            assert not b.page_exceptions, f"[{b.name}] Unhandled exceptions: {b.page_exceptions}"

        print("ALL DAY 27 DISTRIBUTED MULTI-INSTANCE BROWSER E2E SCENARIOS PASSED!")
    finally:
        await asyncio.gather(b_hong.close(), b_dev.close())
        for proc in (frontend_a, frontend_b, backend_a, backend_b):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    proc.kill()

        try:
            store.reset()
        except Exception:
            pass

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
    asyncio.run(run_distributed_e2e())
