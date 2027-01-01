"""
Relay Day 21 — Multi-Browser MVP E2E Integration Test Suite

실행 전 요구사항:
- PostgreSQL `Relay` 컨테이너 실행 중 (seed 계정: admin@relay.local, developer@relay.local, employee@relay.local / password123)
- Google Chrome 설치 (macOS 기본 경로 또는 CHROME_BIN 환경변수 지정)
- Backend 가상환경 (`backend/.venv`) 및 Frontend 의존성 (`frontend/node_modules`) 설치 완료

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_mvp_e2e.py
"""

import asyncio
from datetime import date, timedelta
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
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


def http_json(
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
        f"{BACKEND_URL}{path}",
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


class CDPBrowser:
    def __init__(self, name: str, debug_port: int):
        self.name = name
        self.debug_port = debug_port
        self.user_data_dir = tempfile.mkdtemp(prefix=f"relay_mvp_e2e_{name}_")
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
                "--window-size=1440,960",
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

        self.ws = await websockets.connect(ws_url, max_size=10 * 1024 * 1024)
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

    async def set_offline(self, offline: bool) -> None:
        await self.send(
            "Network.emulateNetworkConditions",
            {
                "offline": offline,
                "latency": 0,
                "downloadThroughput": -1,
                "uploadThroughput": -1,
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
        "document.querySelector('form.login-form') !== null",
        desc="login form visible",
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
        timeout=10.0,
        desc=f"logged in as {email}",
    )


async def ui_logout(browser: CDPBrowser) -> None:
    await browser.eval(
        """(() => {
          const btn = Array.from(document.querySelectorAll('button')).find(
            b => b.textContent.trim() === '로그아웃'
          );
          btn.click();
          return true;
        })()"""
    )
    await browser.wait_for(
        "window.location.pathname === '/login'",
        desc="redirected to /login after logout",
    )


async def run_mvp_e2e() -> None:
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

    created_issue_ids: list[int] = []
    created_leave_doc_ids: list[int] = []
    current_year = date.today().year
    created_temp_balance_id: int | None = None

    with SessionLocal() as db:
        orig_bal = db.execute(
            sa.text(
                "SELECT id, used_days, remaining_days FROM leave_balances "
                "WHERE user_id = 3 AND year = :yr"
            ),
            {"yr": current_year},
        ).mappings().first()
        if orig_bal:
            original_balance = dict(orig_bal)
        else:
            new_row = db.execute(
                sa.text(
                    "INSERT INTO leave_balances (user_id, year, total_days, used_days, remaining_days) "
                    "VALUES (3, :yr, 15.00, 1.00, 14.00) "
                    "RETURNING id, used_days, remaining_days"
                ),
                {"yr": current_year},
            ).mappings().first()
            db.commit()
            assert new_row is not None
            created_temp_balance_id = int(new_row["id"])
            original_balance = dict(new_row)

    b1 = CDPBrowser("browser1", 9224)
    b2 = CDPBrowser("browser2", 9225)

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

        await b1.start()
        await b2.start()
        print("[SETUP] Backend, Frontend, and 2 independent Chrome browsers started")

        # ================================================================
        # SCENARIO D (Part 1): Unauthenticated & expired JWT blocked
        # ================================================================
        await b1.goto(f"{FRONTEND_URL}/issues")
        await b1.wait_for("window.location.pathname === '/login'", desc="unauth blocked")

        expired_tok = create_access_token(subject="3", expires_delta=timedelta(seconds=-10))
        await b1.eval(f"localStorage.setItem('access_token', {json.dumps(expired_tok)})")
        await b1.goto(f"{FRONTEND_URL}/issues")
        await b1.wait_for(
            "window.location.pathname === '/login' && localStorage.getItem('access_token') === null",
            desc="expired JWT blocked",
        )
        print("[PASS] Scenario D (Part 1): Unauthenticated & expired JWT blocked")

        # ================================================================
        # SCENARIO A: 연차 신청 -> 1차 승인 -> 2차 승인 -> 잔액 차감 -> 중복 처리 차단
        # ================================================================
        await ui_login(b1, "employee@relay.local", "password123")
        await b1.eval("document.querySelector('a[href=\"/leave\"]').click()")
        await b1.wait_for(
            "window.location.pathname === '/leave' && document.querySelector('.leave-balance-grid') !== null",
            desc="leave page loaded",
        )

        leave_reason = f"MVP-E2E-연차-{int(time.time())}"
        await b1.eval(
            f"""(() => {{
              const setVal = (el, val) => {{
                const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }};
              const dates = document.querySelectorAll('.leave-request-form input[type="date"]');
              setVal(dates[0], '{current_year}-12-28');
              setVal(dates[1], '{current_year}-12-28');
              setVal(document.querySelector('.leave-request-form textarea'), {json.dumps(leave_reason)});
              document.querySelector('.leave-submit-button').click();
              return true;
            }})()"""
        )
        await b1.wait_for(
            "(document.querySelector('.leave-success')?.textContent || '').includes('완료')",
            desc="leave request submitted",
        )

        with SessionLocal() as db:
            doc_row = db.execute(
                sa.text(
                    "SELECT approval_document_id FROM leave_requests "
                    "WHERE reason = :r ORDER BY id DESC LIMIT 1"
                ),
                {"r": leave_reason},
            ).mappings().first()
            assert doc_row is not None
            leave_doc_id = int(doc_row["approval_document_id"])
            created_leave_doc_ids.append(leave_doc_id)

        # 1차 결재자(시스템관리자) 로그인 및 승인
        await ui_login(b2, "admin@relay.local", "password123")
        await b2.eval("document.querySelector('a[href=\"/approvals\"]').click()")
        await b2.wait_for(
            "document.querySelectorAll('.approval-inbox-row').length >= 1",
            desc="1st approver sees inbox row",
        )
        await b2.eval("document.querySelector('.approval-inbox-row').click()")
        await b2.wait_for("document.querySelector('.approval-approve-button') !== null", desc="approve btn")
        await b2.eval("document.querySelector('.approval-approve-button').click()")
        await b2.wait_for(
            "(document.querySelector('.approval-success')?.textContent || '').includes('승인')",
            desc="1st approval succeeded",
        )

        # 2차 결재자(김개발) 로그인 및 최종 승인
        await ui_logout(b2)
        await ui_login(b2, "developer@relay.local", "password123")
        await b2.eval("document.querySelector('a[href=\"/approvals\"]').click()")
        await b2.wait_for(
            "document.querySelectorAll('.approval-inbox-row').length >= 1",
            desc="2nd approver sees inbox row",
        )
        await b2.eval("document.querySelector('.approval-inbox-row').click()")
        await b2.wait_for("document.querySelector('.approval-approve-button') !== null", desc="approve btn")
        await b2.eval("document.querySelector('.approval-approve-button').click()")
        await b2.wait_for(
            "(document.querySelector('.approval-success')?.textContent || '').includes('승인')",
            desc="final approval succeeded",
        )

        # 잔여 연차 1일 차감 및 중복 승인 차단 확인
        dev_tok = await b2.eval("localStorage.getItem('access_token')")
        dup_status, _ = http_json(
            "POST", f"/api/approvals/{leave_doc_id}/approve", token=dev_tok, body={}
        )
        assert dup_status == 400, f"Expected 400 on duplicate approve, got {dup_status}"

        with SessionLocal() as db:
            rem_after = db.execute(
                sa.text("SELECT remaining_days FROM leave_balances WHERE user_id = 3 AND year = :yr"),
                {"yr": current_year},
            ).scalar()
            assert float(rem_after) == float(original_balance["remaining_days"]) - 1.0
        print("[PASS] Scenario A: Leave request -> 1st/2nd approval -> balance deducted -> duplicate blocked")

        # ================================================================
        # SCENARIO B: 이슈 등록 -> 권한 없는 사용자 수정 차단 -> 개발자 담당자/상태/우선순위 변경 & 이력 확인
        # ================================================================
        await b1.eval("document.querySelector('a[href=\"/issues\"]').click()")
        await b1.wait_for(
            "window.location.pathname === '/issues' && document.querySelectorAll('.issue-form select option').length > 0",
            desc="issues page dynamic common codes loaded",
        )

        issue_title = f"MVP-E2E-이슈-{int(time.time())}"
        await b1.eval(
            f"""(() => {{
              const setVal = (el, val) => {{
                const proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, val);
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }};
              setVal(document.querySelector('.issue-form input[type="text"]'), {json.dumps(issue_title)});
              setVal(document.querySelector('.issue-form textarea'), 'Day 21 MVP 통합 이슈 설명');
              document.querySelector('.issue-form button[type="submit"]').click();
              return true;
            }})()"""
        )
        await b1.wait_for(
            f"(document.querySelector('.issue-table')?.textContent || '').includes({json.dumps(issue_title)})",
            desc="issue created in list",
        )

        with SessionLocal() as db:
            row = db.execute(
                sa.text("SELECT id FROM issues WHERE title = :t ORDER BY id DESC LIMIT 1"),
                {"t": issue_title},
            ).mappings().first()
            e2e_issue_id = int(row["id"])
            created_issue_ids.append(e2e_issue_id)

        # 홍길동(EMPLOYEE): 상세 패널에 수정 박스 미노출 + 직접 PATCH 403 차단
        await b1.eval(
            f"""(() => {{
              Array.from(document.querySelectorAll('.issue-table-row'))
                .find(r => r.textContent.includes({json.dumps(issue_title)})).click();
              return true;
            }})()"""
        )
        await b1.wait_for("document.querySelector('.issue-detail-panel') !== null", desc="detail open")
        has_manage_box_for_emp = await b1.eval("document.querySelector('.issue-manage-box') !== null")
        assert not has_manage_box_for_emp, "EMPLOYEE should not see issue manage box"

        hong_tok = await b1.eval("localStorage.getItem('access_token')")
        emp_patch_status, _ = http_json(
            "PATCH", f"/api/issues/{e2e_issue_id}", token=hong_tok, body={"status": "IN_PROGRESS"}
        )
        assert emp_patch_status == 403, f"Expected 403 for EMPLOYEE PATCH, got {emp_patch_status}"

        # 김개발(DEVELOPER): 상태 필터(OPEN) 적용 -> 상태(IN_PROGRESS)/담당자(김개발)/우선순위(URGENT) 변경
        await b2.eval("document.querySelector('a[href=\"/issues\"]').click()")
        await b2.wait_for(
            f"(document.querySelector('.issue-table')?.textContent || '').includes({json.dumps(issue_title)})",
            desc="dev sees issue",
        )
        # Apply OPEN status filter so changing to IN_PROGRESS tests filter exclusion consistency
        await b2.eval(
            """(() => {
              const sel = document.querySelector('select[aria-label="상태 필터"]');
              Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set.call(sel, 'OPEN');
              sel.dispatchEvent(new Event('change', { bubbles: true }));
              return true;
            })()"""
        )
        await asyncio.sleep(0.4)
        await b2.eval(
            f"""(() => {{
              Array.from(document.querySelectorAll('.issue-table-row'))
                .find(r => r.textContent.includes({json.dumps(issue_title)})).click();
              return true;
            }})()"""
        )
        await b2.wait_for("document.querySelector('.issue-manage-box') !== null", desc="dev sees manage box")

        await b2.eval(
            """(() => {
              const setSel = (sel, val) => {
                Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, 'value').set.call(sel, val);
                sel.dispatchEvent(new Event('change', { bubbles: true }));
              };
              setSel(document.querySelector('select[aria-label="이슈 상태 변경"]'), 'IN_PROGRESS');
              setSel(document.querySelector('select[aria-label="이슈 담당자 변경"]'), '2');
              setSel(document.querySelector('select[aria-label="이슈 우선순위 변경"]'), 'URGENT');
              return true;
            })()"""
        )
        await b2.wait_for(
            "!document.querySelector('.issue-manage-box button[type=\"submit\"]').disabled",
            desc="save button enabled",
        )
        await b2.eval("document.querySelector('.issue-manage-box button[type=\"submit\"]').click()")
        await b2.wait_for(
            "(document.querySelector('.issue-manage-box .issue-success')?.textContent || '').includes('수정')",
            desc="issue updated",
        )
        # Verify 3 new history entries rendered (CREATE + STATUS_CHANGE + ASSIGN + PRIORITY_CHANGE = 4)
        await b2.wait_for(
            "document.querySelectorAll('.issue-history-item').length === 4",
            desc="4 history items rendered",
        )
        # Verify filter exclusion notice rendered while detail stays open cleanly
        excluded_notice = await b2.eval(
            "(document.querySelector('.issue-detail-panel')?.textContent || '').includes('필터 결과에서는 제외')"
        )
        assert excluded_notice, "Expected filter exclusion notice when status changed outside OPEN filter"
        print("[PASS] Scenario B: Issue create, RBAC block, status/assignee/priority PATCH, histories, filter consistency")

        # ================================================================
        # SCENARIO D (Part 2): 내부 메모 작성 & 일반 직원 비노출 / 알림 미전달
        # ================================================================
        await b2.eval(
            """(() => {
              const cb = document.querySelector('.issue-internal-toggle input[type="checkbox"]');
              cb.click();
              const ta = document.querySelector('.issue-detail-panel textarea');
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, '개발자 전용 내부 메모 테스트');
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              return true;
            })()"""
        )
        await b2.wait_for(
            "document.querySelector('.issue-internal-toggle input[type=\"checkbox\"]').checked",
            desc="internal checkbox checked",
        )
        await b2.eval("document.querySelector('.issue-comment-form button[type=\"submit\"]').click()")
        await b2.wait_for(
            "(document.querySelector('.issue-comment-list')?.textContent || '').includes('개발자 전용 내부 메모 테스트')",
            desc="dev sees internal comment",
        )

        # 홍길동(EMPLOYEE)이 같은 이슈 댓글 조회 시 내부 메모 비노출
        status_c, emp_comments = http_json(
            "GET", f"/api/issues/{e2e_issue_id}/comments", token=hong_tok
        )
        assert status_c == 200 and len(emp_comments) == 0, f"EMPLOYEE saw internal comment: {emp_comments}"
        print("[PASS] Scenario D (Part 2): Internal comment visible to DEVELOPER, hidden from EMPLOYEE")

        # ================================================================
        # SCENARIO C: 멘션 / 실시간 알림 / @all 권한 / 오프라인 재연결 복구 / 읽음
        # ================================================================
        # 홍길동(EMPLOYEE)이 '@' 입력 -> ALL 미노출 확인 + @김개발 멘션 전송
        await b1.eval(
            """(() => {
              const ta = document.querySelector('.issue-detail-panel textarea');
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, '@');
              ta.selectionStart = ta.selectionEnd = 1;
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              return true;
            })()"""
        )
        await b1.wait_for("document.querySelectorAll('.mention-option').length > 0", desc="mention list")
        hong_opts = await b1.eval(
            "Array.from(document.querySelectorAll('.mention-option')).map(el => el.textContent.trim())"
        )
        assert not any("ALL" in o for o in hong_opts), f"EMPLOYEE should not see @all: {hong_opts}"

        await b1.eval(
            """(() => {
              const opt = Array.from(document.querySelectorAll('.mention-option')).find(el => el.textContent.includes('김개발'));
              opt.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
              return true;
            })()"""
        )
        await b1.wait_for("document.querySelectorAll('.mention-chip').length === 1", desc="chip added")
        await b1.eval(
            """(() => {
              const ta = document.querySelector('.issue-detail-panel textarea');
              const next = ta.value + '실시간 알림 확인';
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, next);
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              return true;
            })()"""
        )
        await b1.wait_for(
            "document.querySelector('.issue-detail-panel textarea').value.includes('실시간 알림 확인')",
            desc="comment ready",
        )
        await b1.eval("document.querySelector('.issue-comment-form button[type=\"submit\"]').click()")

        # 김개발 브라우저 실시간 배지 증가 -> 클릭 -> 이슈 상세 자동 이동 & 읽음 처리
        await b2.wait_for(
            "document.querySelector('.notification-badge')?.textContent === '1'",
            timeout=8.0,
            desc="dev realtime badge=1",
        )
        await b2.eval("document.querySelector('.notification-bell-button').click()")
        await b2.wait_for("document.querySelector('.notification-item.unread') !== null", desc="unread item")
        await b2.eval("document.querySelector('.notification-item.unread').click()")
        await b2.wait_for(
            f"window.location.search.includes('issueId={e2e_issue_id}') && document.querySelector('.notification-badge') === null",
            desc="clicked notification navigated and marked read",
        )

        # 오프라인 -> 멘션 -> 재연결 복구 -> 모두 읽음
        await b2.set_offline(True)
        await asyncio.sleep(1.0)

        status_off, _ = http_json(
            "POST",
            f"/api/issues/{e2e_issue_id}/comments",
            token=hong_tok,
            body={
                "content": "@김개발 오프라인 복구 검증",
                "mentions": [{"target_type": "USER", "target_id": 2}],
            },
        )
        assert status_off == 201

        await b2.set_offline(False)
        await b2.wait_for(
            "document.querySelector('.notification-badge')?.textContent === '1'",
            timeout=15.0,
            desc="dev recovered missed notification on reconnect",
        )
        await b2.eval("document.querySelector('.notification-bell-button').click()")
        await b2.wait_for("document.querySelector('.notification-read-all-button') !== null", desc="read-all btn")
        await b2.eval("document.querySelector('.notification-read-all-button').click()")
        await b2.wait_for("document.querySelector('.notification-badge') === null", desc="all marked read")
        print("[PASS] Scenario C: Mention, @all RBAC, realtime delivery, click-to-open, offline reconnect recovery, read-all")

        # ================================================================
        # SCENARIO E: UI 회귀 (Dashboard, ComingSoon /users & /departments, Light/Dark Mode, 0 exceptions)
        # ================================================================
        await b1.goto(f"{FRONTEND_URL}/users")
        await b1.wait_for(
            "(document.querySelector('.users-page')?.textContent || '').includes('사용자 목록')",
            desc="/users read-only directory page",
        )
        await b1.goto(f"{FRONTEND_URL}/departments")
        await b1.wait_for(
            "(document.querySelector('.coming-soon-card')?.textContent || '').includes('준비 중')",
            desc="/departments coming soon page",
        )
        theme_before = await b1.eval("document.documentElement.dataset.theme")
        await b1.eval("document.querySelector('.relay-login-theme').click()")
        theme_after = await b1.eval("document.documentElement.dataset.theme")
        assert theme_before != theme_after, "Theme toggle failed"
        await b1.eval("document.querySelector('.relay-login-theme').click()")

        # 로그아웃 후 타 계정 전환 시 이전 사용자 데이터 미노출
        await ui_logout(b2)
        await ui_login(b2, "admin@relay.local", "password123")
        admin_header = await b2.eval("document.querySelector('.header-user-info')?.textContent || ''")
        assert "시스템관리자" in admin_header

        assert len(b1.page_exceptions) == 0, f"Browser 1 console exceptions: {b1.page_exceptions}"
        assert len(b2.page_exceptions) == 0, f"Browser 2 console exceptions: {b2.page_exceptions}"
        print("[PASS] Scenario E: UI regression (/users, /departments, Light/Dark, account switch, 0 console exceptions)")

    finally:
        await b1.close()
        await b2.close()
        backend_proc.terminate()
        frontend_proc.terminate()
        for proc in (backend_proc, frontend_proc):
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

        with SessionLocal() as db:
            if created_issue_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM notifications WHERE entity_type = 'ISSUE' AND entity_id = ANY(:ids)"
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
            if created_leave_doc_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM leave_requests WHERE approval_document_id = ANY(:ids)"
                    ),
                    {"ids": created_leave_doc_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM approval_histories WHERE approval_document_id = ANY(:ids)"
                    ),
                    {"ids": created_leave_doc_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM approval_lines WHERE approval_document_id = ANY(:ids)"
                    ),
                    {"ids": created_leave_doc_ids},
                )
                db.execute(
                    sa.text("DELETE FROM approval_documents WHERE id = ANY(:ids)"),
                    {"ids": created_leave_doc_ids},
                )
            if created_temp_balance_id is not None:
                db.execute(
                    sa.text("DELETE FROM leave_balances WHERE id = :id"),
                    {"id": created_temp_balance_id},
                )
            elif original_balance:
                db.execute(
                    sa.text(
                        "UPDATE leave_balances SET used_days = :u, remaining_days = :r WHERE id = :id"
                    ),
                    {
                        "u": original_balance["used_days"],
                        "r": original_balance["remaining_days"],
                        "id": original_balance["id"],
                    },
                )
            db.commit()
        print("[CLEANUP] All temporary E2E data cleaned up and seed state preserved")


if __name__ == "__main__":
    asyncio.run(run_mvp_e2e())
