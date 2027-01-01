"""
Relay Day 28-B — Notification UX Enhancement Multi-Browser & Multi-Tab Distributed E2E Suite

검증 시나리오:
- Asset Check: /sounds/relay-classic.wav, relay-soft.wav, relay-digital.wav HTTP 200 정적 제공 검증
- Scenario A: 채팅 @사용자 멘션 -> NotificationBell 배지 + Toast 표시 + Audio play() 요청 확인
              -> Toast 클릭 시 읽음 처리 및 채널/메시지 이동
- Scenario B: 스레드 답글 멘션 -> Toast 클릭 시 ThreadPanel 자동 오픈
              + 이슈 댓글 멘션 -> Toast 클릭 시 /issues?issueId=... 이동
- Scenario C: 알림 설정 모달 -> 음원 변경(digital), 볼륨 변경(80%), 미리 듣기(DB 알림 미생성),
              알림음 OFF, Toast 유지 시간(3초), Toast OFF -> 새로고침 후 설정 유지 및 Bell 정상 동작
- Scenario D: 동일 브라우저 프로필 다중 탭(Tab 1 + Tab 2, 동일 user-data-dir -> localStorage/Web Locks/BroadcastChannel 공유)
              -> 1건 멘션 수신 시 두 탭 합산 Audio play 1회 + Toast 1건만 표시
              -> 대표 탭 종료 후 남은 탭이 다음 멘션 정상 수신
              -> Presence ONLINE 유지
- Scenario E: 독립 Backend 2개(8000/8001) + 격리된 임시 Redis 컨테이너 중단/복구
              -> 장애 중 DB에 저장된 과거 멘션 알림은 Redis 복구 시 Bell/unread_count만 복구되고
                 알림음/Toast는 재발생하지 않음
              -> 복구 이후 신규 실시간 멘션은 알림음 + Toast 정상 동작
- Scenario F: 계정 전환(로그아웃 -> 다른 사용자 로그인) 시 이전 사용자 Toast/설정 격리
              + 강퇴된 비공개 채널 알림 클릭 시 메시지 원문 미노출 및 0 Console Exceptions

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_notification_ux_e2e.py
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
import websockets

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
FRONTEND_DIR = os.path.join(ROOT_DIR, "frontend")

sys.path.insert(0, os.path.join(ROOT_DIR, "tests", "e2e"))
os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)

from app.core.database import SessionLocal
from test_collaboration_integration_e2e import ui_logout
from test_distributed_e2e import ui_login_at
from test_realtime_chat_e2e import CDPBrowser

BACKEND_A_URL = "http://127.0.0.1:8000"
BACKEND_B_URL = "http://127.0.0.1:8001"
FRONTEND_A_URL = "http://localhost:5173"
FRONTEND_B_URL = "http://localhost:5174"

AUDIO_SPY_SCRIPT = """
(() => {
  if (window.__relayAudioSpyInstalled) return;
  window.__relayAudioSpyInstalled = true;
  window.__relayAudioPlays = [];
  const origPlay = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () {
    try {
      window.__relayAudioPlays.push({
        src: this.currentSrc || this.src || '',
        volume: this.volume,
        ts: Date.now(),
      });
    } catch (_) {}
    if (typeof origPlay === 'function') {
      try {
        const res = origPlay.apply(this, arguments);
        if (res && typeof res.catch === 'function') {
          return res.catch(() => undefined);
        }
      } catch (_) {}
    }
    return Promise.resolve();
  };
  return true;
})()
"""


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


class CDPTab:
    """Controls a secondary page target inside an existing Chrome profile."""

    def __init__(self, name: str, target_id: str, ws_url: str):
        self.name = name
        self.target_id = target_id
        self.ws_url = ws_url
        self.ws = None
        self.cmd_id = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.page_exceptions: list[str] = []
        self._reader_task: asyncio.Task | None = None

    async def connect(self) -> None:
        self.ws = await websockets.connect(
            self.ws_url, max_size=20 * 1024 * 1024
        )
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
            raise RuntimeError(
                f"[{self.name}] JS eval error: {res['exceptionDetails']}"
            )
        return res.get("result", {}).get("value")

    async def wait_for(
        self, js_condition: str, timeout: float = 12.0, desc: str = ""
    ):
        deadline = time.time() + timeout
        last_val = None
        while time.time() < deadline:
            last_val = await self.eval(js_condition)
            if last_val:
                return last_val
            await asyncio.sleep(0.15)
        raise TimeoutError(
            f"[{self.name}] Timeout waiting for {desc or js_condition} (last={last_val})"
        )

    async def close_ws(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass


async def install_audio_spy(target: CDPBrowser | CDPTab) -> None:
    await target.send(
        "Page.addScriptToEvaluateOnNewDocument", {"source": AUDIO_SPY_SCRIPT}
    )
    await target.eval(AUDIO_SPY_SCRIPT)


async def get_audio_plays(target: CDPBrowser | CDPTab) -> list[dict]:
    res = await target.eval("window.__relayAudioPlays || []")
    return list(res or [])


async def reset_audio_plays(target: CDPBrowser | CDPTab) -> None:
    await target.eval("(() => { window.__relayAudioPlays = []; return true; })()")


async def open_same_profile_tab(
    primary: CDPBrowser, url: str, name: str
) -> CDPTab:
    created = await primary.send("Target.createTarget", {"url": "about:blank"})
    target_id = created["targetId"]

    ws_url = None
    deadline = time.time() + 10.0
    while time.time() < deadline:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{primary.debug_port}/json/list", timeout=2
        ) as resp:
            targets = json.loads(resp.read().decode("utf-8"))
            for t in targets:
                if t.get("id") == target_id and t.get("webSocketDebuggerUrl"):
                    ws_url = t["webSocketDebuggerUrl"]
                    break
        if ws_url:
            break
        await asyncio.sleep(0.15)

    if not ws_url:
        raise RuntimeError(f"Failed to locate CDP target {target_id}")

    tab = CDPTab(name, target_id, ws_url)
    await tab.connect()
    await install_audio_spy(tab)
    await tab.goto(url)
    return tab


async def run_notification_ux_e2e() -> None:
    redis_port = 16392
    redis_container = f"Relay-Redis-Day28B-{os.getpid()}"
    redis_url = f"redis://127.0.0.1:{redis_port}/0"
    prefix = f"relay_day28b_e2e_{os.getpid()}_{int(time.time())}"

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

    with SessionLocal() as db:
        rows = db.execute(
            sa.text("SELECT id, last_seen_at FROM users WHERE id IN (1, 2, 3)")
        ).all()
        original_last_seen = {int(uid): ts for uid, ts in rows}
        max_notif_id_before = (
            db.execute(sa.text("SELECT COALESCE(MAX(id), 0) FROM notifications")).scalar()
            or 0
        )
        max_comment_id_before = (
            db.execute(
                sa.text("SELECT COALESCE(MAX(id), 0) FROM issue_comments")
            ).scalar()
            or 0
        )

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
        env={**common_backend_env, "INSTANCE_ID": "ux-node-a"},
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
        env={**common_backend_env, "INSTANCE_ID": "ux-node-b"},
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
    b_dev = CDPBrowser("ux_dev_b", 9291)
    dev_tab2: CDPTab | None = None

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

        # ------------------------------------------------------------------
        # Asset Check: 3 WAV 파일 정적 제공 확인
        # ------------------------------------------------------------------
        for wav_name in (
            "relay-classic.wav",
            "relay-soft.wav",
            "relay-digital.wav",
        ):
            with urllib.request.urlopen(
                f"{FRONTEND_B_URL}/sounds/{wav_name}", timeout=5
            ) as resp:
                data = resp.read()
                assert resp.status == 200, f"WAV HTTP status failed: {wav_name}"
                assert data[:4] == b"RIFF", f"Invalid WAV header: {wav_name}"
                assert len(data) > 10_000
        print("[PASS] Static WAV Assets: all 3 Relay WAV files served via HTTP 200")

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

        st, pub_ch = _api(
            BACKEND_A_URL,
            "POST",
            "/api/channels",
            admin_token,
            {
                "name": f"ux-pub-{os.getpid()}",
                "channel_type": "PUBLIC",
                "member_ids": [2, 3],
            },
        )
        assert st == 201
        created_channel_ids.append(pub_ch["id"])

        st, priv_ch = _api(
            BACKEND_A_URL,
            "POST",
            "/api/channels",
            admin_token,
            {
                "name": f"ux-priv-{os.getpid()}",
                "channel_type": "PRIVATE",
                "member_ids": [2, 3],
            },
        )
        assert st == 201
        created_channel_ids.append(priv_ch["id"])

        # 개발자 브라우저(Node B) 로그인 + Audio Spy 설치
        await b_dev.start()
        await install_audio_spy(b_dev)
        await ui_login_at(
            b_dev, FRONTEND_B_URL, "developer@relay.local", "password123"
        )
        await b_dev.wait_for(
            "document.querySelector('.notification-bell-button') !== null",
            desc="dev logged in and bell mounted",
        )
        await asyncio.sleep(0.6)

        # 초기 로그인 시 Toast 및 Audio 재생이 절대 발생하지 않았는지 확인
        initial_toasts = await b_dev.eval(
            "document.querySelectorAll('.notification-toast-card').length"
        )
        initial_plays = await get_audio_plays(b_dev)
        assert initial_toasts == 0, f"Unexpected Toast on initial load: {initial_toasts}"
        assert len(initial_plays) == 0, f"Unexpected audio on initial load: {initial_plays}"

        # ------------------------------------------------------------------
        # Scenario A: 채팅 @사용자 멘션 -> Toast + Audio play() + 클릭 이동/읽음
        # ------------------------------------------------------------------
        st, chat_msg = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 실시간 토스트 및 알림음 확인 메시지",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201

        await b_dev.wait_for(
            "document.querySelectorAll('.notification-toast-card').length === 1",
            desc="Scenario A: chat mention Toast visible",
        )
        plays_a = await get_audio_plays(b_dev)
        assert len(plays_a) == 1, f"Expected 1 audio play, got {plays_a}"
        assert "relay-classic.wav" in plays_a[0]["src"]
        assert abs(plays_a[0]["volume"] - 0.6) < 0.02

        # Toast 클릭 -> /chat?channelId=...&messageId=... 이동 + Toast 제거
        await b_dev.eval(
            "document.querySelector('.notification-toast-action').click()"
        )
        await b_dev.wait_for(
            f"window.location.pathname === '/chat' && window.location.search.includes('channelId={pub_ch['id']}') && window.location.search.includes('messageId={chat_msg['id']}')",
            desc="Scenario A: navigated to chat message on Toast click",
        )
        await b_dev.wait_for(
            "document.querySelectorAll('.notification-toast-card').length === 0",
            desc="Scenario A: Toast dismissed on click",
        )
        print("[PASS] Scenario A: chat mention Toast + classic WAV play + click deep-link")

        # ------------------------------------------------------------------
        # Scenario B: 스레드 답글 멘션 + 이슈 댓글 멘션 Toast 클릭 이동
        # ------------------------------------------------------------------
        await asyncio.sleep(1.1)  # 1s cooldown 경과
        await reset_audio_plays(b_dev)

        st, thread_reply = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages/{chat_msg['id']}/replies",
            emp_token,
            {
                "content": "@김개발 스레드 토스트 확인 답글",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201

        await b_dev.wait_for(
            "document.querySelector('.notification-toast-action')?.textContent?.includes('스레드 확인하기')",
            desc="Scenario B: thread mention Toast visible",
        )
        await b_dev.eval(
            "document.querySelector('.notification-toast-action').click()"
        )
        await b_dev.wait_for(
            f"window.location.search.includes('threadParentId={chat_msg['id']}') && document.querySelector('[aria-label=\"스레드 패널\"]') !== null",
            desc="Scenario B: thread panel opened from Toast click",
        )

        # 이슈 댓글 멘션
        await asyncio.sleep(1.1)
        await reset_audio_plays(b_dev)
        st, issues_list = _api(BACKEND_A_URL, "GET", "/api/issues", emp_token)
        assert st == 200 and len(issues_list) > 0
        target_issue_id = issues_list[0]["id"]

        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/issues/{target_issue_id}/comments",
            emp_token,
            {
                "content": "@김개발 이슈 멘션 토스트 검증 댓글",
                "is_internal": False,
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201

        await b_dev.wait_for(
            "document.querySelector('.notification-toast-action')?.textContent?.includes('이슈 확인하기')",
            desc="Scenario B: issue mention Toast visible",
        )
        plays_b = await get_audio_plays(b_dev)
        assert len(plays_b) == 1
        await b_dev.eval(
            "document.querySelector('.notification-toast-action').click()"
        )
        await b_dev.wait_for(
            f"window.location.pathname === '/issues' && window.location.search.includes('issueId={target_issue_id}')",
            desc="Scenario B: navigated to issue detail on Toast click",
        )
        print("[PASS] Scenario B: thread & issue mention Toast deep-link navigation")

        # ------------------------------------------------------------------
        # Scenario C: 알림 설정 모달 (음원/볼륨/미리듣기/OFF/유지시간/새로고침 유지)
        # ------------------------------------------------------------------
        await reset_audio_plays(b_dev)
        st, before_notifs = _api(BACKEND_B_URL, "GET", "/api/notifications", dev_token)
        assert st == 200
        notif_count_before_preview = len(before_notifs)

        await b_dev.eval(
            "document.querySelector('.notification-settings-trigger').click()"
        )
        await b_dev.wait_for(
            "document.querySelector('[aria-labelledby=\"notification-settings-title\"]') !== null",
            desc="Scenario C: settings modal open",
        )
        # Relay Digital 선택, 볼륨 80%, Toast 3초, 미리 듣기 클릭
        await b_dev.eval(
            """(() => {
              const radio = document.querySelector('input[name="relay-notification-sound"][value="digital"]');
              radio.click();
              const slider = document.getElementById('notification-volume-slider');
              const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
              setter.call(slider, '80');
              slider.dispatchEvent(new Event('input', { bubbles: true }));
              slider.dispatchEvent(new Event('change', { bubbles: true }));
              const durBtn = Array.from(document.querySelectorAll('.notification-duration-button'))
                .find((b) => b.textContent.trim() === '3초');
              durBtn.click();
              const previewBtn = Array.from(document.querySelectorAll('button'))
                .find((b) => b.textContent.includes('알림음 미리 듣기'));
              previewBtn.click();
              return true;
            })()"""
        )
        await b_dev.wait_for(
            "(window.__relayAudioPlays || []).length >= 1",
            desc="Scenario C: preview sound played",
        )
        plays_preview = await get_audio_plays(b_dev)
        assert "relay-digital.wav" in plays_preview[-1]["src"]
        assert abs(plays_preview[-1]["volume"] - 0.8) < 0.02

        # 미리 듣기는 DB 알림을 생성하지 않음
        st, after_notifs = _api(BACKEND_B_URL, "GET", "/api/notifications", dev_token)
        assert st == 200 and len(after_notifs) == notif_count_before_preview

        # Toast OFF + Sound OFF 설정 후 새로고침 -> 설정 유지 + Bell만 갱신
        await b_dev.eval(
            """(() => {
              const soundSwitch = document.querySelector('input[aria-label="알림음 사용"]');
              if (soundSwitch.checked) soundSwitch.click();
              const toastSwitch = document.querySelector('input[aria-label="Toast 팝업 표시"]');
              if (toastSwitch.checked) toastSwitch.click();
              const closeBtn = Array.from(document.querySelectorAll('.notification-settings-footer button'))
                .find((b) => b.textContent.trim() === '닫기');
              closeBtn.click();
              return true;
            })()"""
        )
        await b_dev.goto(f"{FRONTEND_B_URL}/chat")
        await b_dev.wait_for(
            "document.querySelector('.notification-bell-button') !== null",
            desc="Scenario C: reloaded with persisted settings",
        )
        await asyncio.sleep(0.5)
        await reset_audio_plays(b_dev)

        st, unread_before = _api(
            BACKEND_B_URL, "GET", "/api/notifications/unread-count", dev_token
        )
        assert st == 200

        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 음소거 및 토스트 OFF 상태 테스트",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201

        expected_unread = unread_before["unread_count"] + 1
        await b_dev.wait_for(
            f"document.querySelector('.notification-badge')?.textContent?.trim() === '{expected_unread}'",
            desc="Scenario C: Bell unread badge updated while sound & Toast OFF",
        )
        await asyncio.sleep(0.5)
        assert (
            await b_dev.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
            == 0
        )
        assert len(await get_audio_plays(b_dev)) == 0

        # 다음 시나리오들을 위해 기본값 복원 (sound ON, classic, 60%, Toast ON, 5s)
        await b_dev.eval(
            """(() => {
              document.querySelector('.notification-settings-trigger').click();
              return true;
            })()"""
        )
        await b_dev.wait_for(
            "document.querySelector('[aria-labelledby=\"notification-settings-title\"]') !== null",
            desc="Scenario C: reopen settings modal to reset",
        )
        await b_dev.eval(
            """(() => {
              const resetBtn = Array.from(document.querySelectorAll('.notification-settings-footer button'))
                .find((b) => b.textContent.trim() === '기본값 복원');
              resetBtn.click();
              const closeBtn = Array.from(document.querySelectorAll('.notification-settings-footer button'))
                .find((b) => b.textContent.trim() === '닫기');
              closeBtn.click();
              return true;
            })()"""
        )
        print("[PASS] Scenario C: Notification Settings persistence, preview, mute/Toast OFF & reset")

        # ------------------------------------------------------------------
        # Scenario D: 동일 브라우저 프로필 다중 탭 중복 알림 방지 + 대표 탭 전환
        # ------------------------------------------------------------------
        dev_tab2 = await open_same_profile_tab(
            b_dev, f"{FRONTEND_B_URL}/chat", "ux_dev_tab2"
        )
        await dev_tab2.wait_for(
            "document.querySelector('.notification-bell-button') !== null",
            desc="Scenario D: tab2 mounted in same Chrome profile",
        )
        await asyncio.sleep(1.2)
        await reset_audio_plays(b_dev)
        await reset_audio_plays(dev_tab2)

        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 다중 탭 단일 대표 알림 검증",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201

        # 두 탭 중 정확히 1개 탭에서만 Toast 1건 + Audio play 1회 발생해야 함
        deadline = time.time() + 10.0
        total_toasts = 0
        while time.time() < deadline:
            t1 = await b_dev.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
            t2 = await dev_tab2.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
            total_toasts = int(t1) + int(t2)
            if total_toasts >= 1:
                break
            await asyncio.sleep(0.15)

        await asyncio.sleep(0.6)  # 지연 중복이 발생하지 않는지 추가 대기
        t1 = int(
            await b_dev.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
        )
        t2 = int(
            await dev_tab2.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
        )
        p1 = await get_audio_plays(b_dev)
        p2 = await get_audio_plays(dev_tab2)
        assert t1 + t2 == 1, f"Expected exactly 1 Toast across 2 tabs, got tab1={t1}, tab2={t2}"
        assert len(p1) + len(p2) == 1, f"Expected exactly 1 Audio play across 2 tabs, got p1={p1}, p2={p2}"

        # Tab 2 종료 후 남은 Tab 1이 정상적으로 대표가 되어 다음 멘션 수신 + Presence ONLINE 유지
        await dev_tab2.close_ws()
        await b_dev.send("Target.closeTarget", {"targetId": dev_tab2.target_id})
        dev_tab2 = None
        await asyncio.sleep(1.2)

        # 남은 기존 Toast 닫기
        await b_dev.eval(
            "document.querySelectorAll('.notification-toast-close').forEach((b) => b.click())"
        )
        await asyncio.sleep(0.4)
        await reset_audio_plays(b_dev)

        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 대표 탭 종료 후 남은 탭 인계 검증",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201
        await b_dev.wait_for(
            "document.querySelectorAll('.notification-toast-card').length === 1",
            desc="Scenario D: surviving tab receives next mention Toast",
        )
        assert len(await get_audio_plays(b_dev)) == 1

        st, dev_presence = _api(BACKEND_A_URL, "GET", "/api/presence/2", admin_token)
        assert st == 200 and dev_presence["status"] == "ONLINE"
        print("[PASS] Scenario D: same-profile multi-tab single-alert coordination & failover")

        # ------------------------------------------------------------------
        # Scenario E: Redis 장애 중 DB 저장된 과거 알림은 복구 시 음원/Toast 미발생
        #             -> 복구 후 신규 실시간 멘션은 정상 발생
        # ------------------------------------------------------------------
        await b_dev.eval(
            "document.querySelectorAll('.notification-toast-close').forEach((b) => b.click())"
        )
        await asyncio.sleep(0.4)
        await reset_audio_plays(b_dev)

        st, unread_before_outage = _api(
            BACKEND_B_URL, "GET", "/api/notifications/unread-count", dev_token
        )
        assert st == 200

        # 임시 Redis 중단 및 장애 감지(503) 확인
        subprocess.run(
            ["docker", "stop", redis_container],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        deadline = time.time() + 10.0
        st_p = 200
        while time.time() < deadline:
            st_p, _ = _api(BACKEND_B_URL, "GET", "/api/presence", dev_token)
            if st_p == 503:
                break
            await asyncio.sleep(0.3)
        assert st_p == 503, f"Expected 503 during Redis outage, got {st_p}"

        # 장애 중 Node A에서 멘션 메시지 작성 -> DB 저장 성공, cross-node 실시간 전달 불가
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 Redis 장애 중 저장된 과거 멘션",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201
        await asyncio.sleep(0.6)

        # 임시 Redis 복구
        subprocess.run(
            ["docker", "start", redis_container],
            check=True,
            stdout=subprocess.DEVNULL,
        )

        # Bell unread_count는 복구되지만 과거 알림에 대해 Toast / Audio는 발생하면 안 됨!
        expected_after_recovery = unread_before_outage["unread_count"] + 1
        await b_dev.wait_for(
            f"document.querySelector('.notification-badge')?.textContent?.trim() === '{expected_after_recovery}'",
            timeout=15.0,
            desc="Scenario E: Bell unread_count recovered after Redis restart",
        )
        await asyncio.sleep(0.6)
        assert (
            await b_dev.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
            == 0
        ), "Outage-recovered notification must NOT show Toast"
        assert (
            len(await get_audio_plays(b_dev)) == 0
        ), "Outage-recovered notification must NOT play sound"

        # 두 백엔드 인스턴스의 AsyncRedisManager Pub/Sub 재구독 완료 대기
        pubsub_channel = f"{prefix}:socketio"
        sub_deadline = time.time() + 15.0
        num_subs = 0
        while time.time() < sub_deadline:
            out = subprocess.check_output(
                [
                    "docker",
                    "exec",
                    redis_container,
                    "redis-cli",
                    "PUBSUB",
                    "NUMSUB",
                    pubsub_channel,
                ],
                text=True,
            ).strip().splitlines()
            if len(out) >= 2 and out[1].isdigit():
                num_subs = int(out[1])
                if num_subs >= 1:
                    break
            await asyncio.sleep(0.3)
        assert (
            num_subs >= 1
        ), f"Expected >=1 Redis Pub/Sub subscriber (Node B) after recovery, got {num_subs}"

        # 복구 이후 신규 실시간 멘션은 정상적으로 Toast + Audio 발생
        await asyncio.sleep(1.1)
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 Redis 복구 후 신규 실시간 멘션",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201
        await b_dev.wait_for(
            "document.querySelectorAll('.notification-toast-card').length === 1",
            timeout=12.0,
            desc="Scenario E: post-recovery live mention triggers Toast",
        )
        assert len(await get_audio_plays(b_dev)) == 1
        print("[PASS] Scenario E: Redis outage recovery suppresses past Toast/sound, live resumes")

        # ------------------------------------------------------------------
        # Scenario F: 계정 전환 격리 + 강퇴된 PRIVATE 채널 메시지 원문 비노출
        # ------------------------------------------------------------------
        # 대시보드로 이동한 상태에서 비공개 채널 멘션 수신 -> Toast에 원문 미포함 확인
        await b_dev.goto(f"{FRONTEND_B_URL}/")
        await b_dev.wait_for(
            "document.querySelector('.notification-bell-button') !== null",
            desc="Scenario F: dev navigated to dashboard",
        )
        await asyncio.sleep(0.5)

        secret_body = "ULTRA_SECRET_PRIVATE_BODY_28B"
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{priv_ch['id']}/messages",
            emp_token,
            {
                "content": f"@김개발 {secret_body}",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201

        await b_dev.wait_for(
            "document.querySelectorAll('.notification-toast-card').length === 1",
            desc="Scenario F: private channel mention Toast visible",
        )
        toast_text = await b_dev.eval(
            "document.querySelector('.notification-toast-region')?.innerText || ''"
        )
        assert secret_body not in toast_text, (
            f"PRIVATE message body leaked into Toast: {toast_text}"
        )

        # 개발자를 PRIVATE 채널에서 강퇴 후 해당 Toast 클릭 -> 원문 미노출 확인
        st, _ = _api(
            BACKEND_A_URL,
            "DELETE",
            f"/api/channels/{priv_ch['id']}/members/2",
            admin_token,
        )
        assert st == 200
        await asyncio.sleep(0.4)

        await b_dev.eval(
            "document.querySelector('.notification-toast-action').click()"
        )
        await b_dev.wait_for(
            f"window.location.pathname === '/chat' && window.location.search.includes('channelId={priv_ch['id']}')",
            desc="Scenario F: navigated to chat after clicking kicked private channel Toast",
        )
        await asyncio.sleep(0.8)

        page_text = await b_dev.eval("document.body.innerText")
        assert secret_body not in page_text, "PRIVATE message body leaked after kick!"

        # 새 Toast 하나 띄운 상태에서 로그아웃 -> 홍길동으로 로그인 -> 김개발의 Toast가 남아있지 않아야 함
        await asyncio.sleep(1.1)
        st, _ = _api(
            BACKEND_A_URL,
            "POST",
            f"/api/channels/{pub_ch['id']}/messages",
            emp_token,
            {
                "content": "@김개발 로그아웃 직전 토스트 정리 검증",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert st == 201
        await b_dev.wait_for(
            "document.querySelectorAll('.notification-toast-card').length === 1",
            desc="Scenario F: Toast visible right before logout",
        )

        await ui_logout(b_dev)
        await ui_login_at(
            b_dev, FRONTEND_B_URL, "employee@relay.local", "password123"
        )
        await b_dev.wait_for(
            "document.querySelector('.notification-bell-button') !== null",
            desc="Scenario F: employee logged in after dev logout",
        )
        await asyncio.sleep(0.4)
        assert (
            await b_dev.eval(
                "document.querySelectorAll('.notification-toast-card').length"
            )
            == 0
        ), "Previous user's Toast leaked after account switch!"

        assert (
            len(b_dev.page_exceptions) == 0
        ), f"Browser page exceptions detected: {b_dev.page_exceptions}"
        print("[PASS] Scenario F: account switch isolation, PRIVATE security & 0 page exceptions")
        print("ALL DAY 28-B NOTIFICATION UX E2E SCENARIOS PASSED!")

    finally:
        if dev_tab2:
            await dev_tab2.close_ws()
        await b_dev.close()
        for proc in (frontend_b, frontend_a, backend_b, backend_a):
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        subprocess.run(
            ["docker", "rm", "-f", redis_container],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # 테스트가 생성한 DB 레코드만 정리 (기존 사용자/시드/수동 UAT 데이터 보존)
        with SessionLocal() as db:
            db.execute(
                sa.text("DELETE FROM notifications WHERE id > :max_id"),
                {"max_id": max_notif_id_before},
            )
            db.execute(
                sa.text("DELETE FROM issue_comments WHERE id > :max_id"),
                {"max_id": max_comment_id_before},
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
                        "DELETE FROM message_reactions WHERE message_id IN ("
                        "  SELECT id FROM messages WHERE channel_id = ANY(:ids)"
                        ")"
                    ),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM messages WHERE channel_id = ANY(:ids) "
                        "AND parent_message_id IS NOT NULL"
                    ),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM messages WHERE channel_id = ANY(:ids)"),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM channel_members WHERE channel_id = ANY(:ids)"
                    ),
                    {"ids": created_channel_ids},
                )
                db.execute(
                    sa.text("DELETE FROM channels WHERE id = ANY(:ids)"),
                    {"ids": created_channel_ids},
                )
            for uid, orig_ts in original_last_seen.items():
                db.execute(
                    sa.text("UPDATE users SET last_seen_at = :ts WHERE id = :uid"),
                    {"ts": orig_ts, "uid": uid},
                )
            db.commit()


if __name__ == "__main__":
    asyncio.run(run_notification_ux_e2e())
