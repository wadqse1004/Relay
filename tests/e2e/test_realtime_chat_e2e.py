"""
Relay Day 24 — Multi-Browser Realtime Chat with Socket.IO E2E Test Suite

실행 전 요구사항:
- PostgreSQL `Relay` 컨테이너 실행 중
- Google Chrome 설치 (macOS 기본 경로 또는 CHROME_BIN 환경변수)
- Backend 가상환경(`backend/.venv`) 및 Frontend 의존성(`frontend/node_modules`) 설치 완료

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_realtime_chat_e2e.py
"""

import asyncio
from datetime import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import sqlalchemy as sa
import websockets

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")

os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)

from app.core.database import SessionLocal
from app.core.security import create_access_token

CHROME_BIN = os.environ.get(
    "CHROME_BIN",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)
FRONTEND_URL = "http://localhost:5173"
BACKEND_URL = "http://127.0.0.1:8000"


def _api_json(method: str, path: str, token: str, body: dict | None = None):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
    }
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{BACKEND_URL}{path}", data=data, headers=headers, method=method
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else None


class CDPBrowser:
    def __init__(self, name: str, debug_port: int):
        self.name = name
        self.debug_port = debug_port
        self.user_data_dir = tempfile.mkdtemp(prefix=f"relay_rt_chat_e2e_{name}_")
        self.proc: subprocess.Popen | None = None
        self.ws = None
        self.cmd_id = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.page_exceptions: list[str] = []
        self._reader_task: asyncio.Task | None = None

    async def start(self) -> None:
        self.proc = subprocess.Popen(
            [
                CHROME_BIN,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--window-size=1440,920",
                f"--remote-debugging-port={self.debug_port}",
                f"--user-data-dir={self.user_data_dir}",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        ws_url = None
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.debug_port}/json/list", timeout=1
                ) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                    for t in targets:
                        if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                            ws_url = t["webSocketDebuggerUrl"]
                            break
                    if ws_url:
                        break
            except Exception:
                await asyncio.sleep(0.2)

        if not ws_url:
            raise RuntimeError(f"Chrome {self.name} failed to expose CDP endpoint")

        self.ws = await websockets.connect(ws_url, max_size=20 * 1024 * 1024)
        self._reader_task = asyncio.create_task(self._read_loop())

        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("Network.enable")

    async def _read_loop(self) -> None:
        assert self.ws is not None
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self.pending.pop(msg["id"], None)
                    if fut and not fut.done():
                        if "error" in msg:
                            fut.set_exception(RuntimeError(str(msg["error"])))
                        else:
                            fut.set_result(msg.get("result", {}))
                elif msg.get("method") == "Runtime.exceptionThrown":
                    details = msg.get("params", {}).get("exceptionDetails", {})
                    desc = (
                        details.get("exception", {}).get("description")
                        or details.get("text")
                        or str(details)
                    )
                    self.page_exceptions.append(desc)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def send(self, method: str, params: dict | None = None) -> dict:
        assert self.ws is not None
        self.cmd_id += 1
        cid = self.cmd_id
        fut = asyncio.get_running_loop().create_future()
        self.pending[cid] = fut
        await self.ws.send(
            json.dumps({"id": cid, "method": method, "params": params or {}})
        )
        return await asyncio.wait_for(fut, timeout=15.0)

    async def goto(self, url: str) -> None:
        await self.send("Page.navigate", {"url": url})
        await asyncio.sleep(0.5)

    async def eval(self, expression: str):
        res = await self.send(
            "Runtime.evaluate",
            {
                "expression": f"(async () => {{ return ({expression}); }})()",
                "awaitPromise": True,
                "returnByValue": True,
            },
        )
        if "exceptionDetails" in res:
            raise RuntimeError(f"[{self.name}] JS eval error: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def wait_for(self, js_condition: str, timeout: float = 12.0, desc: str = ""):
        deadline = time.time() + timeout
        last_val = None
        while time.time() < deadline:
            last_val = await self.eval(js_condition)
            if last_val:
                return last_val
            await asyncio.sleep(0.15)
        raise AssertionError(
            f"[{self.name}] Timeout waiting for ({desc}): {js_condition} (last={last_val})"
        )

    async def set_offline(self, offline: bool) -> None:
        await self.send(
            "Network.emulateNetworkConditions",
            {
                "offline": offline,
                "latency": 0,
                "downloadThroughput": 0 if offline else -1,
                "uploadThroughput": 0 if offline else -1,
            },
        )

    async def close(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
        shutil.rmtree(self.user_data_dir, ignore_errors=True)


async def ui_login(browser: CDPBrowser, email: str, password: str) -> None:
    await browser.goto(f"{FRONTEND_URL}/login")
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
        desc=f"logged in as {email}",
    )


async def send_chat_message_ui(browser: CDPBrowser, text: str) -> None:
    await browser.eval(
        f"""(() => {{
          const ta = document.querySelector('textarea[aria-label="메시지 입력"]');
          Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, {json.dumps(text)});
          ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
          return true;
        }})()"""
    )
    await browser.eval(
        """(() => {
          const btn = document.querySelector('.chat-send-button');
          btn.click();
          return true;
        })()"""
    )


async def select_channel_ui(browser: CDPBrowser, channel_name: str) -> None:
    await browser.wait_for(
        f"""Array.from(document.querySelectorAll('.chat-channel-item')).some(b => b.textContent.includes({json.dumps(channel_name)}))""",
        desc=f"channel {channel_name} visible in sidebar",
    )
    await browser.eval(
        f"""(() => {{
          const btn = Array.from(document.querySelectorAll('.chat-channel-item')).find(b => b.textContent.includes({json.dumps(channel_name)}));
          btn.click();
          return true;
        }})()"""
    )
    await browser.wait_for(
        f"""document.querySelector('.chat-channel-header h1')?.textContent === {json.dumps(channel_name)}""",
        desc=f"channel header {channel_name}",
    )


async def count_exact_messages(browser: CDPBrowser, text: str) -> int:
    return int(
        await browser.eval(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).filter(el => el.textContent === {json.dumps(text)}).length"""
        )
    )


async def run_realtime_chat_e2e() -> None:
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
    b_hong = CDPBrowser("hong", 9231)
    b_dev = CDPBrowser("dev", 9232)
    b_admin = CDPBrowser("admin", 9233)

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

        await asyncio.gather(b_hong.start(), b_dev.start(), b_admin.start())
        print("[SETUP] Backend, Frontend, and 3 Headless Chrome browsers ready")

        # Seed channels for realtime isolation & unread badge tests
        suffix = datetime.now().strftime("%H%M%S")
        hong_token = create_access_token(subject="3")

        ch_a_name = f"rt-pub-a-{suffix}"
        ch_b_name = f"rt-priv-b-{suffix}"
        ch_c_name = f"rt-unread-c-{suffix}"

        _, ch_a = _api_json(
            "POST",
            "/api/channels",
            hong_token,
            {"name": ch_a_name, "description": "실시간 공개 A", "channel_type": "PUBLIC", "member_ids": [2]},
        )
        created_channel_ids.append(ch_a["id"])

        _, ch_b = _api_json(
            "POST",
            "/api/channels",
            hong_token,
            {"name": ch_b_name, "description": "실시간 비공개 B", "channel_type": "PRIVATE", "member_ids": [1]},
        )
        created_channel_ids.append(ch_b["id"])

        _, ch_c = _api_json(
            "POST",
            "/api/channels",
            hong_token,
            {"name": ch_c_name, "description": "미읽음 배지 C", "channel_type": "PUBLIC", "member_ids": [2]},
        )
        created_channel_ids.append(ch_c["id"])

        # Login all 3 independent browsers & navigate to /chat
        await asyncio.gather(
            ui_login(b_hong, "employee@relay.local", "password123"),
            ui_login(b_dev, "developer@relay.local", "password123"),
            ui_login(b_admin, "admin@relay.local", "password123"),
        )
        await asyncio.gather(
            b_hong.goto(f"{FRONTEND_URL}/chat"),
            b_dev.goto(f"{FRONTEND_URL}/chat"),
            b_admin.goto(f"{FRONTEND_URL}/chat"),
        )

        # Wait for realtime connection indicator in all 3 browsers
        for b in (b_hong, b_dev, b_admin):
            await b.wait_for(
                "document.querySelector('.chat-connection-status.connected') !== null",
                desc="socket connected status",
            )
        print("[1] All 3 browsers logged in and connected to shared Socket.IO")

        # Select Channel A on Hong & Dev, Channel B on Admin
        await select_channel_ui(b_hong, ch_a_name)
        await select_channel_ui(b_dev, ch_a_name)
        await select_channel_ui(b_admin, ch_b_name)
        await asyncio.sleep(0.3)

        # 2. Bidirectional realtime messaging + sender dedupe + channel isolation
        msg_1 = f"홍길동 실시간 메시지 {suffix}"
        await send_chat_message_ui(b_hong, msg_1)

        await b_dev.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(msg_1)})""",
            desc="dev receives msg_1 realtime",
        )
        await asyncio.sleep(0.3)
        assert await count_exact_messages(b_hong, msg_1) == 1, "Sender saw duplicate message!"
        assert await count_exact_messages(b_dev, msg_1) == 1, "Receiver saw duplicate message!"
        assert await count_exact_messages(b_admin, msg_1) == 0, "Admin in Channel B saw Channel A message!"

        msg_2 = f"김개발 양방향 응답 {suffix}"
        await send_chat_message_ui(b_dev, msg_2)
        await b_hong.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(msg_2)})""",
            desc="hong receives msg_2 realtime",
        )
        await asyncio.sleep(0.3)
        assert await count_exact_messages(b_dev, msg_2) == 1, "Dev saw duplicate own message!"
        assert await count_exact_messages(b_hong, msg_2) == 1, "Hong saw duplicate remote message!"
        print("[2] Bidirectional realtime delivery, sender dedupe, and channel isolation PASS")

        # 3. Cross-channel unread badge update (Dev stays on Channel A while Hong posts 2 msgs in Channel C)
        await select_channel_ui(b_hong, ch_c_name)
        await send_chat_message_ui(b_hong, f"채널C 미읽음1 {suffix}")
        await b_hong.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(f'채널C 미읽음1 {suffix}')})""",
            desc="ch_c msg 1 sent",
        )
        await send_chat_message_ui(b_hong, f"채널C 미읽음2 {suffix}")
        await b_hong.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(f'채널C 미읽음2 {suffix}')})""",
            desc="ch_c msg 2 sent",
        )

        # Dev's sidebar shows unread badge == 2 on Channel C without reload!
        await b_dev.wait_for(
            f"""(() => {{
              const btn = Array.from(document.querySelectorAll('.chat-channel-item')).find(b => b.textContent.includes({json.dumps(ch_c_name)}));
              return btn && btn.querySelector('.chat-unread-badge')?.textContent === '2';
            }})()""",
            desc="dev unread badge 2 on Channel C",
        )

        # Dev clicks Channel C -> reads both messages and unread badge clears
        await select_channel_ui(b_dev, ch_c_name)
        await b_dev.wait_for(
            f"""(() => {{
              const btn = Array.from(document.querySelectorAll('.chat-channel-item')).find(b => b.textContent.includes({json.dumps(ch_c_name)}));
              return btn && btn.querySelector('.chat-unread-badge') === null;
            }})()""",
            desc="dev unread badge cleared on Channel C",
        )
        print("[3] Cross-channel unread badge & read sync PASS")

        # 4. Offline -> multiple messages created -> reconnect recovery without duplicates
        await select_channel_ui(b_hong, ch_a_name)
        await select_channel_ui(b_dev, ch_a_name)
        await asyncio.sleep(0.3)

        await b_dev.set_offline(True)
        await b_dev.wait_for(
            "document.querySelector('.chat-connection-status.connected') === null",
            desc="dev enters offline/reconnecting state",
        )

        offline_msgs = [
            f"오프라인 누락 메시지 1 {suffix}",
            f"오프라인 누락 메시지 2 {suffix}",
            f"오프라인 누락 메시지 3 {suffix}",
        ]
        for m in offline_msgs:
            _api_json("POST", f"/api/channels/{ch_a['id']}/messages", hong_token, {"content": m})

        # Confirm Hong sees all 3 immediately
        await b_hong.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(offline_msgs[-1])})""",
            desc="hong sees all offline msgs",
        )

        # Bring Dev back online -> automatic reconnect & after_id recovery
        await b_dev.set_offline(False)
        await b_dev.wait_for(
            "document.querySelector('.chat-connection-status.connected') !== null",
            timeout=15.0,
            desc="dev reconnected",
        )
        await b_dev.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(offline_msgs[-1])})""",
            timeout=12.0,
            desc="dev recovered missed messages",
        )
        for m in offline_msgs:
            assert await count_exact_messages(b_dev, m) == 1, f"Duplicate or missing recovered msg: {m}"
        print("[4] Offline -> multi-message reconnect recovery (0 duplicates) PASS")

        # 5. Kick Dev from Channel A -> immediate removal notice & realtime messages blocked
        await b_hong.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('멤버'));
              btn.click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            "document.querySelector('.chat-member-panel') !== null", desc="member panel open"
        )
        await b_hong.eval(
            """(() => {
              const rows = Array.from(document.querySelectorAll('.chat-member-row'));
              const devRow = rows.find(r => r.textContent.includes('김개발'));
              const kickBtn = Array.from(devRow.querySelectorAll('button')).find(b => b.textContent.includes('내보내기'));
              kickBtn.click();
              return true;
            })()"""
        )
        await b_hong.wait_for(
            """Array.from(document.querySelectorAll('.chat-member-row button.chat-danger-button')).some(b => b.textContent === '확인')""",
            desc="kick confirm button",
        )
        await b_hong.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.chat-member-row button.chat-danger-button')).find(b => b.textContent === '확인');
              btn.click();
              return true;
            })()"""
        )

        # Dev sees removal notice and Channel A disappears from Dev's sidebar
        await b_dev.wait_for(
            "document.querySelector('.chat-banner-notice') !== null",
            desc="dev sees channel removed notice",
        )
        await b_dev.wait_for(
            f"""!Array.from(document.querySelectorAll('.chat-channel-item')).some(b => b.textContent.includes({json.dumps(ch_a_name)}))""",
            desc="ch_a removed from dev sidebar",
        )

        post_kick_msg = f"강퇴 후 비공개 전달 금지 {suffix}"
        await send_chat_message_ui(b_hong, post_kick_msg)
        await b_hong.wait_for(
            f"""Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(post_kick_msg)})""",
            desc="hong sent post-kick msg",
        )
        await asyncio.sleep(0.5)
        assert await count_exact_messages(b_dev, post_kick_msg) == 0, "Kicked user received realtime message!"
        print("[5] Kick revocation & realtime block PASS")

        # 6. Existing Mention & Realtime NotificationBell regression on shared Socket
        _, issue = _api_json(
            "POST",
            "/api/issues",
            hong_token,
            {
                "application_id": 1,
                "issue_type": "FEATURE",
                "priority": "MEDIUM",
                "title": f"Day24 공용소켓 알림 회귀 {suffix}",
                "description": "채팅 화면에서 실시간 멘션 알림 수신 검증",
            },
        )
        created_issue_ids.append(issue["id"])

        _api_json(
            "POST",
            f"/api/issues/{issue['id']}/comments",
            hong_token,
            {
                "content": "@김개발 공유 소켓 알림 확인",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )

        # Dev (still on /chat!) immediately receives realtime NotificationBell badge update
        await b_dev.wait_for(
            "document.querySelector('.notification-badge') !== null && Number(document.querySelector('.notification-badge').textContent) >= 1",
            desc="dev NotificationBell badge increments on /chat",
        )
        print("[6] Existing Mention & realtime NotificationBell on shared socket PASS")

        # 7. Light / Dark Mode toggle + Logout isolation + 0 console exceptions
        await b_hong.eval("(document.querySelector('.relay-login-theme').click(), true)")
        await b_hong.wait_for(
            "document.documentElement.dataset.theme === 'dark'", desc="dark mode active"
        )
        await b_hong.eval("(document.querySelector('.relay-login-theme').click(), true)")
        await b_hong.wait_for(
            "document.documentElement.dataset.theme === 'light'", desc="light mode active"
        )

        # Logout Dev -> redirected to /login and chat state inaccessible
        await b_dev.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.main-header button')).find(b => b.textContent.includes('로그아웃'));
              btn.click();
              return true;
            })()"""
        )
        await b_dev.wait_for(
            "window.location.pathname === '/login'", desc="dev redirected to /login"
        )

        for b in (b_hong, b_dev, b_admin):
            assert not b.page_exceptions, f"[{b.name}] Unhandled console exceptions: {b.page_exceptions}"

        print("[7] Light/Dark mode, logout isolation, and 0 console exceptions PASS")
        print("ALL DAY 24 REALTIME CHAT E2E SCENARIOS PASSED!")
    finally:
        await asyncio.gather(b_hong.close(), b_dev.close(), b_admin.close())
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
    asyncio.run(run_realtime_chat_e2e())
