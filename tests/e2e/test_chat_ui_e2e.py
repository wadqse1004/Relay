"""
Relay Day 23 — Multi-Browser Chat UI & Channel Management E2E Test Suite

실행 전 요구사항:
- PostgreSQL `Relay` 컨테이너 실행 중
- Google Chrome 설치 (macOS 기본 경로 또는 CHROME_BIN 환경변수)
- Backend 가상환경(`backend/.venv`) 및 Frontend 의존성(`frontend/node_modules`) 설치 완료

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_chat_ui_e2e.py

선택 환경변수:
  CHAT_SCREENSHOT_DIR=/path/to/dir  (지정 시 Light/Dark Mode 채팅 화면 스크린샷 저장)
"""

import asyncio
import base64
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

CHROME_BIN = os.environ.get(
    "CHROME_BIN",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)
FRONTEND_URL = "http://localhost:5173"
BACKEND_URL = "http://127.0.0.1:8000"
SCREENSHOT_DIR = os.environ.get("CHAT_SCREENSHOT_DIR", "")


class CDPBrowser:
    def __init__(self, name: str, debug_port: int):
        self.name = name
        self.debug_port = debug_port
        self.user_data_dir = tempfile.mkdtemp(prefix=f"relay_chat_e2e_{name}_")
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

    async def wait_for(self, js_condition: str, timeout: float = 10.0, desc: str = ""):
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

    async def capture_screenshot(self, filepath: str) -> None:
        res = await self.send("Page.captureScreenshot", {"format": "png"})
        raw_bytes = base64.b64decode(res["data"])
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, "wb") as f:
            f.write(raw_bytes)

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
    await browser.wait_for("document.querySelector('form.login-form') !== null", desc="login form")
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


async def run_chat_ui_e2e() -> None:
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
    b_dev = CDPBrowser("dev", 9226)
    b_hong = CDPBrowser("hong", 9227)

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

        await b_dev.start()
        await b_hong.start()
        print("[SETUP] Backend, Frontend, and 2 Headless Chrome browsers ready")

        # 1. Login both users and open /chat
        await ui_login(b_dev, "developer@relay.local", "password123")
        await ui_login(b_hong, "employee@relay.local", "password123")

        await b_dev.eval("document.querySelector('a[href=\"/chat\"]').click()")
        await b_dev.wait_for(
            "window.location.pathname === '/chat' && document.querySelector('.chat-channel-sidebar') !== null",
            desc="dev on /chat",
        )
        await b_hong.eval("document.querySelector('a[href=\"/chat\"]').click()")
        await b_hong.wait_for(
            "window.location.pathname === '/chat' && document.querySelector('.chat-channel-sidebar') !== null",
            desc="hong on /chat",
        )

        ts = int(time.time())
        pub_name = f"E2E-공개채널-{ts}"
        priv_name = f"E2E-비공개채널-{ts}"

        # 2. 김개발 creates a PUBLIC channel via UI Modal -> auto-selected
        await b_dev.eval(
            "Array.from(document.querySelectorAll('.chat-channel-sidebar button')).find(b => b.textContent.includes('새 채널')).click()"
        )
        await b_dev.wait_for("document.querySelector('.chat-modal') !== null", desc="create modal open")
        await b_dev.eval(
            f"""(() => {{
              const setVal = (el, val) => {{
                const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }};
              setVal(document.querySelector('.chat-modal input[type="text"]'), {json.dumps(pub_name)});
              setVal(document.querySelector('.chat-modal textarea'), 'Day 23 채팅 UI E2E 공개 채널');
              document.querySelector('.chat-modal button[type="submit"]').click();
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            f"(document.querySelector('.chat-channel-header h1')?.textContent || '') === {json.dumps(pub_name)}",
            desc="public channel created and auto-selected",
        )

        # 3. 김개발 creates a PRIVATE channel via UI Modal
        await b_dev.eval(
            "Array.from(document.querySelectorAll('.chat-channel-sidebar button')).find(b => b.textContent.includes('새 채널')).click()"
        )
        await b_dev.wait_for("document.querySelector('.chat-modal') !== null", desc="create modal open 2")
        await b_dev.eval(
            f"""(() => {{
              const setVal = (el, val) => {{
                const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }};
              setVal(document.querySelector('.chat-modal input[type="text"]'), {json.dumps(priv_name)});
              document.querySelector('.chat-modal input[value="PRIVATE"]').click();
              return true;
            }})()"""
        )
        await b_dev.wait_for("document.querySelector('.chat-modal input[value=\"PRIVATE\"]').checked", desc="private selected")
        await b_dev.eval("document.querySelector('.chat-modal button[type=\"submit\"]').click()")
        await b_dev.wait_for(
            f"(document.querySelector('.chat-channel-header h1')?.textContent || '') === {json.dumps(priv_name)}",
            desc="private channel created and auto-selected",
        )

        with SessionLocal() as db:
            rows = db.execute(
                sa.text("SELECT id, name FROM channels WHERE name IN (:n1, :n2)"),
                {"n1": pub_name, "n2": priv_name},
            ).mappings().all()
            ch_map = {r["name"]: int(r["id"]) for r in rows}
            pub_id = ch_map[pub_name]
            priv_id = ch_map[priv_name]
            created_channel_ids.extend([pub_id, priv_id])

        print("[PASS] Public & Private channel creation + auto-selection")

        # 4. 홍길동 browses public channels -> sees pub_name, NEVER sees priv_name, joins pub_name
        await b_hong.eval(
            "Array.from(document.querySelectorAll('.chat-channel-sidebar button')).find(b => b.textContent.trim() === '탐색').click()"
        )
        await b_hong.wait_for("document.querySelector('.chat-browse-list') !== null", desc="browse list loaded")
        browse_text = await b_hong.eval("document.querySelector('.chat-browse-list').textContent")
        assert pub_name in browse_text, f"Public channel missing in browse: {browse_text}"
        assert priv_name not in browse_text, f"Private channel leaked in browse: {browse_text}"

        await b_hong.eval(
            f"""(() => {{
              const item = Array.from(document.querySelectorAll('.chat-browse-item')).find(
                el => el.textContent.includes({json.dumps(pub_name)})
              );
              item.querySelector('button').click();
              return true;
            }})()"""
        )
        await b_hong.wait_for(
            f"(document.querySelector('.chat-channel-header h1')?.textContent || '') === {json.dumps(pub_name)}",
            desc="hong joined public channel",
        )
        print("[PASS] Public browse & self-join + Private channel hidden from non-member")

        # 5. Seed 35 earlier messages in pub_id to verify cursor pagination ('이전 메시지 더 보기')
        with SessionLocal() as db:
            text_type_id = db.execute(
                sa.text(
                    "SELECT cc.id FROM common_codes cc JOIN code_groups cg ON cg.id = cc.group_id "
                    "WHERE cg.code = 'MESSAGE_TYPE' AND cc.code = 'TEXT'"
                )
            ).scalar()
            for i in range(35):
                ts_msg = datetime(2026, 12, 24, 9, i // 60, i % 60)
                db.execute(
                    sa.text(
                        "INSERT INTO messages (channel_id, sender_id, message_type_id, content, created_by, created_at, updated_by, updated_at) "
                        "VALUES (:cid, 2, :tid, :content, 2, :ts, 2, :ts)"
                    ),
                    {"cid": pub_id, "tid": text_type_id, "content": f"이전 대화 기록 #{i + 1}", "ts": ts_msg},
                )
            db.commit()

        # Switch 김개발 to pub_name and send a new multi-line message + safe XSS text check
        await b_dev.eval(
            f"""(() => {{
              const btn = Array.from(document.querySelectorAll('.chat-channel-item')).find(
                el => el.textContent.includes({json.dumps(pub_name)})
              );
              btn.click();
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            "(document.querySelector('.chat-message-list')?.textContent || '').includes('이전 대화 기록 #35')",
            desc="dev loaded latest 30 messages",
        )

        # Verify '이전 메시지 더 보기' loads older 5 messages without duplicates and preserves scroll
        await b_dev.wait_for(
            "Array.from(document.querySelectorAll('.chat-message-list button')).some(b => b.textContent.includes('이전 메시지 더 보기'))",
            desc="load older button present",
        )
        await b_dev.eval(
            "Array.from(document.querySelectorAll('.chat-message-list button')).find(b => b.textContent.includes('이전 메시지 더 보기')).click()"
        )
        await b_dev.wait_for(
            "document.querySelectorAll('.chat-message-item').length === 35",
            desc="older 5 messages prepended (total 35)",
        )
        first_msg_text = await b_dev.eval(
            "document.querySelector('.chat-message-item .chat-message-content')?.textContent || ''"
        )
        assert first_msg_text == "이전 대화 기록 #1", f"Expected first message #1, got {first_msg_text}"

        # Send message from 김개발 (including multiline + HTML characters for safe text rendering check)
        sent_text = "안녕하세요! Day 23 채팅 UI 확인\n<script>alert('xss')</script> 안전 렌더링"
        await b_dev.eval(
            f"""(() => {{
              const ta = document.querySelector('.chat-composer textarea');
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, {json.dumps(sent_text)});
              ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            "document.querySelector('.chat-composer textarea').value.includes('Day 23')",
            desc="composer value updated",
        )
        await b_dev.eval("document.querySelector('.chat-send-button').click()")
        await b_dev.wait_for(
            "(document.querySelector('.chat-message-list')?.textContent || '').includes('안전 렌더링')",
            desc="dev sees sent message",
        )
        # Verify script tag rendered strictly as text, NOT executed/injected
        script_nodes = await b_dev.eval("document.querySelectorAll('.chat-message-list script').length")
        assert script_nodes == 0, "Unsafe HTML rendering detected!"

        # Reload 홍길동 on /chat -> sees 김개발's message via REST + updates read position in DB!
        await b_hong.goto(f"{FRONTEND_URL}/chat")
        await b_hong.wait_for(
            "(document.querySelector('.chat-message-list')?.textContent || '').includes('안전 렌더링')",
            desc="hong sees dev message via REST",
        )

        # Open member panel on 김개발 & verify member list + capture Light & Dark Mode screenshots!
        await b_dev.eval(
            "Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('멤버')).click()"
        )
        await b_dev.wait_for("document.querySelector('.chat-member-panel') !== null", desc="member panel open")

        if SCREENSHOT_DIR:
            # Ensure Light Mode first
            cur_theme = await b_dev.eval("document.documentElement.dataset.theme")
            if cur_theme == "dark":
                await b_dev.eval("document.querySelector('.relay-login-theme').click()")
                await asyncio.sleep(0.3)
            await b_dev.capture_screenshot(os.path.join(SCREENSHOT_DIR, "chat_light_mode.png"))

            # Toggle to Dark Mode and capture screenshot
            await b_dev.eval("document.querySelector('.relay-login-theme').click()")
            await asyncio.sleep(0.3)
            await b_dev.capture_screenshot(os.path.join(SCREENSHOT_DIR, "chat_dark_mode.png"))

            # Restore Light Mode
            await b_dev.eval("document.querySelector('.relay-login-theme').click()")
            await asyncio.sleep(0.2)
            print(f"[INFO] Saved Light/Dark Mode screenshots to {SCREENSHOT_DIR}")

        # Verify read position persisted for 홍길동 in DB
        await asyncio.sleep(0.5)
        with SessionLocal() as db:
            last_read = db.execute(
                sa.text(
                    "SELECT last_read_message_id FROM channel_members "
                    "WHERE channel_id = :cid AND user_id = 3 AND is_active = TRUE"
                ),
                {"cid": pub_id},
            ).scalar()
            assert last_read is not None and last_read > 0, f"Expected last_read_message_id set, got {last_read}"
        print("[PASS] Cursor pagination, message send, XSS-safe render, REST reload & read position verified")

        # 6. Private channel invite flow: 김개발 invites 홍길동 to priv_name
        await b_dev.eval(
            f"""(() => {{
              const btn = Array.from(document.querySelectorAll('.chat-channel-item')).find(
                el => el.textContent.includes({json.dumps(priv_name)})
              );
              btn.click();
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            f"(document.querySelector('.chat-channel-header h1')?.textContent || '') === {json.dumps(priv_name)}",
            desc="dev switched to private channel",
        )
        await b_dev.wait_for(
            "document.querySelector('.chat-member-invite-form select[aria-label=\"초대할 사용자 선택\"]') !== null",
            desc="invite select visible",
        )
        await b_dev.eval(
            """(() => {
              const sel = document.querySelector('select[aria-label="초대할 사용자 선택"]');
              Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set.call(sel, '3');
              sel.dispatchEvent(new Event('change', { bubbles: true }));
              return true;
            })()"""
        )
        await b_dev.wait_for(
            "!document.querySelector('.chat-member-invite-form button[type=\"submit\"]').disabled",
            desc="invite submit enabled",
        )
        await b_dev.eval("document.querySelector('.chat-member-invite-form button[type=\"submit\"]').click()")
        await b_dev.wait_for(
            "(document.querySelector('.chat-member-list')?.textContent || '').includes('홍길동')",
            desc="hong invited to private channel",
        )

        # Sole OWNER attempting to leave private channel while 홍길동 remains -> blocked with error!
        await b_dev.eval(
            "Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.trim() === '나가기').click()"
        )
        await b_dev.wait_for(
            "Array.from(document.querySelectorAll('.chat-channel-header button')).some(b => b.textContent.includes('탈퇴 확인'))",
            desc="leave confirm shown",
        )
        await b_dev.eval(
            "Array.from(document.querySelectorAll('.chat-channel-header button')).find(b => b.textContent.includes('탈퇴 확인')).click()"
        )
        await b_dev.wait_for(
            "(document.querySelector('.chat-banner-error')?.textContent || '').includes('유일한 관리자')",
            desc="sole manager leave error displayed",
        )

        # 홍길동 refreshes /chat and now sees invited private channel!
        await b_hong.goto(f"{FRONTEND_URL}/chat")
        await b_hong.wait_for(
            f"(document.querySelector('.chat-channel-list')?.textContent || '').includes({json.dumps(priv_name)})",
            desc="hong now sees invited private channel",
        )
        print("[PASS] Private channel invite, sole-manager leave block & invited member access verified")

        # 7. Zero unhandled browser exceptions across both sessions
        assert len(b_dev.page_exceptions) == 0, f"Browser dev exceptions: {b_dev.page_exceptions}"
        assert len(b_hong.page_exceptions) == 0, f"Browser hong exceptions: {b_hong.page_exceptions}"
        print("[PASS] Zero unhandled browser exceptions in both Chrome sessions")

    finally:
        await b_dev.close()
        await b_hong.close()
        backend_proc.terminate()
        frontend_proc.terminate()
        for proc in (backend_proc, frontend_proc):
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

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
                    sa.text(
                        "UPDATE messages SET parent_message_id = NULL "
                        "WHERE channel_id = ANY(:ids)"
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
            db.commit()
        print("[CLEANUP] All temporary Chat E2E data cleaned up")


if __name__ == "__main__":
    asyncio.run(run_chat_ui_e2e())
