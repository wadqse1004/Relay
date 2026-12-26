"""
Relay Day 25 — Multi-Browser Chat Advanced Features E2E Test Suite
(Edit, Soft Delete, Thread Replies, Emoji Reactions, Offline State Resync, Security & Regression)

실행 전 요구사항:
- PostgreSQL `Relay` 컨테이너 실행 중
- Google Chrome 설치 (macOS 기본 경로 또는 CHROME_BIN 환경변수)
- Backend 가상환경(`backend/.venv`) 및 Frontend 의존성(`frontend/node_modules`) 설치 완료

실행 명령 (저장소 루트에서):
  backend/.venv/bin/python tests/e2e/test_chat_advanced_e2e.py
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


async def run_chat_advanced_e2e() -> None:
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
    b_hong = CDPBrowser("hong_adv", 9241)
    b_dev = CDPBrowser("dev_adv", 9242)
    b_admin = CDPBrowser("admin_adv", 9243)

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

        suffix = datetime.now().strftime("%H%M%S")
        hong_token = create_access_token(subject="3")

        priv_name = f"adv-priv-{suffix}"
        pub_name = f"adv-pub-{suffix}"

        _, ch_priv = _api_json(
            "POST",
            "/api/channels",
            hong_token,
            {
                "name": priv_name,
                "description": "Day 25 고급 기능 테스트 비공개 채널",
                "channel_type": "PRIVATE",
                "member_ids": [2],
            },
        )
        created_channel_ids.append(ch_priv["id"])

        _, ch_pub = _api_json(
            "POST",
            "/api/channels",
            hong_token,
            {
                "name": pub_name,
                "description": "격리 및 미읽음 검증용 채널",
                "channel_type": "PUBLIC",
                "member_ids": [1, 2],
            },
        )
        created_channel_ids.append(ch_pub["id"])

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

        for b in (b_hong, b_dev, b_admin):
            await b.wait_for(
                "document.querySelector('.chat-connection-status.connected') !== null",
                desc="socket connected",
            )

        await select_channel_ui(b_hong, priv_name)
        await select_channel_ui(b_dev, priv_name)
        await select_channel_ui(b_admin, pub_name)
        await asyncio.sleep(0.3)

        # Admin must NOT see PRIVATE channel in sidebar
        admin_sees_priv = await b_admin.eval(
            f"Array.from(document.querySelectorAll('.chat-channel-item')).some(b => b.textContent.includes({json.dumps(priv_name)}))"
        )
        assert not admin_sees_priv, "Admin saw PRIVATE channel they are not a member of!"

        # 1. Hong sends message -> Dev receives realtime
        orig_text = f"고급기능 원본 메시지 {suffix}"
        await send_chat_message_ui(b_hong, orig_text)
        await b_dev.wait_for(
            f"Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(orig_text)})",
            desc="dev receives orig_text",
        )
        # Dev (non-author) must NOT see 수정 / 삭제 buttons on Hong's message
        dev_sees_edit = await b_dev.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(orig_text)});
              const art = el.closest('article');
              return Array.from(art.querySelectorAll('button')).some(b => b.textContent === '수정' || b.textContent === '삭제');
            }})()"""
        )
        assert not dev_sees_edit, "Non-author saw edit/delete button!"
        print("[1] Realtime send & author-only menu isolation PASS")

        # 2. Hong edits message -> Dev sees edited text + (수정됨) in realtime
        edited_text = f"고급기능 수정 완료 {suffix}"
        await b_hong.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(orig_text)});
              const art = el.closest('article');
              const editBtn = Array.from(art.querySelectorAll('button')).find(b => b.textContent === '수정');
              editBtn.click();
              return true;
            }})()"""
        )
        await b_hong.wait_for(
            "document.querySelector('textarea[aria-label=\"메시지 수정 입력\"]') !== null",
            desc="edit textarea visible",
        )
        await b_hong.eval(
            f"""(() => {{
              const ta = document.querySelector('textarea[aria-label="메시지 수정 입력"]');
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, {json.dumps(edited_text)});
              ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
              const saveBtn = Array.from(document.querySelectorAll('.chat-message-edit-actions button')).find(b => b.textContent === '저장');
              saveBtn.click();
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(edited_text)});
              return Boolean(el && el.closest('article')?.querySelector('.chat-message-edited'));
            }})()""",
            desc="dev sees edited text and (수정됨)",
        )
        print("[2] Realtime message edit & (수정됨) sync PASS")

        # 3. Dev adds & removes reaction 👍 -> Hong sees count realtime with reacted_by_me isolated
        await b_dev.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(edited_text)});
              const art = el.closest('article');
              art.querySelector('button[aria-label="리액션 추가"]').click();
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            "document.querySelector('button[aria-label=\"이모지 👍\"]') !== null",
            desc="emoji picker open",
        )
        await b_dev.eval(
            "(document.querySelector('button[aria-label=\"이모지 👍\"]').click(), true)"
        )

        # Dev has reacted=true, Hong sees count=1 with reacted=false!
        await b_hong.wait_for(
            "document.querySelector('button[aria-label=\"👍 리액션 1개\"]')?.getAttribute('aria-pressed') === 'false'",
            desc="hong sees 👍 count 1 with reacted=false",
        )
        dev_pressed = await b_dev.eval(
            "document.querySelector('button[aria-label=\"👍 리액션 1개\"]')?.getAttribute('aria-pressed')"
        )
        assert dev_pressed == "true", f"Expected dev aria-pressed=true, got {dev_pressed}"

        # Dev clicks 👍 chip to remove -> disappears on Hong too
        await b_dev.eval(
            "(document.querySelector('button[aria-label=\"👍 리액션 1개\"]').click(), true)"
        )
        await b_hong.wait_for(
            "document.querySelector('button[aria-label^=\"👍 리액션\"]') === null",
            desc="hong sees 👍 removed realtime",
        )
        print("[3] Realtime reaction add/remove & viewer reacted_by_me isolation PASS")

        # 4. Thread reply -> Hong opens thread, Dev replies -> Hong's open ThreadPanel & reply_count update realtime
        await b_hong.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(edited_text)});
              const art = el.closest('article');
              const btn = Array.from(art.querySelectorAll('button')).find(b => b.textContent.startsWith('답글'));
              btn.click();
              return true;
            }})()"""
        )
        await b_hong.wait_for(
            "document.querySelector('.chat-thread-panel') !== null",
            desc="hong thread panel open",
        )

        await b_dev.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(edited_text)});
              const art = el.closest('article');
              const btn = Array.from(art.querySelectorAll('button')).find(b => b.textContent.startsWith('답글'));
              btn.click();
              return true;
            }})()"""
        )
        await b_dev.wait_for(
            "document.querySelector('textarea[aria-label=\"스레드 답글 입력\"]') !== null",
            desc="dev thread composer ready",
        )

        reply_text = f"김개발 실시간 스레드 답글 {suffix}"
        await b_dev.eval(
            f"""(() => {{
              const ta = document.querySelector('textarea[aria-label="스레드 답글 입력"]');
              Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(ta, {json.dumps(reply_text)});
              ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
              const submit = document.querySelector('.chat-thread-composer-wrapper .chat-send-button');
              submit.click();
              return true;
            }})()"""
        )

        await b_hong.wait_for(
            f"Array.from(document.querySelectorAll('.chat-thread-replies-list .chat-message-content')).some(el => el.textContent === {json.dumps(reply_text)})",
            desc="hong sees realtime thread reply inside ThreadPanel",
        )
        await b_hong.wait_for(
            "Array.from(document.querySelectorAll('.chat-message-list button')).some(b => b.textContent === '답글 1개')",
            desc="hong main list reply_count == 1",
        )
        # Thread reply must NOT pollute main channel list
        reply_in_main = await b_hong.eval(
            f"Array.from(document.querySelectorAll('.chat-message-list .chat-message-content')).some(el => el.textContent === {json.dumps(reply_text)})"
        )
        assert not reply_in_main, "Thread reply leaked into main message list!"
        print("[4] Realtime thread reply, reply_count update & main list separation PASS")

        # 5. Hong sends a second message & soft-deletes it -> Dev sees "삭제된 메시지입니다." and original gone
        del_target_text = f"삭제될 원본 시크릿 {suffix}"
        await send_chat_message_ui(b_hong, del_target_text)
        await b_dev.wait_for(
            f"Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(del_target_text)})",
            desc="dev sees message to be deleted",
        )
        await b_hong.eval(
            f"""(() => {{
              const el = Array.from(document.querySelectorAll('.chat-message-content')).find(e => e.textContent === {json.dumps(del_target_text)});
              const art = el.closest('article');
              Array.from(art.querySelectorAll('button')).find(b => b.textContent === '삭제').click();
              return true;
            }})()"""
        )
        await b_hong.wait_for(
            "Array.from(document.querySelectorAll('button')).some(b => b.textContent === '삭제 확인')",
            desc="delete confirm visible",
        )
        await b_hong.eval(
            "(Array.from(document.querySelectorAll('button')).find(b => b.textContent === '삭제 확인').click(), true)"
        )
        await b_dev.wait_for(
            f"""(() => {{
              const hasDeleted = Array.from(document.querySelectorAll('.chat-message-deleted')).some(el => el.textContent === '삭제된 메시지입니다.');
              const hasSecret = document.body.textContent.includes({json.dumps(del_target_text)});
              return hasDeleted && !hasSecret;
            }})()""",
            desc="dev sees deleted placeholder without original text",
        )
        print("[5] Realtime soft delete & original content masking PASS")

        # 6. Offline edit / delete / reaction -> reconnect recovery on Dev!
        _, off_msg_edit = _api_json(
            "POST",
            f"/api/channels/{ch_priv['id']}/messages",
            hong_token,
            {"content": f"오프라인전-수정대상-{suffix}"},
        )
        _, off_msg_del = _api_json(
            "POST",
            f"/api/channels/{ch_priv['id']}/messages",
            hong_token,
            {"content": f"오프라인전-삭제대상-{suffix}"},
        )
        await b_dev.wait_for(
            f"Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(f'오프라인전-삭제대상-{suffix}')})",
            desc="dev received both pre-offline messages",
        )

        await b_dev.set_offline(True)
        await b_dev.wait_for(
            "document.querySelector('.chat-connection-status.connected') === null",
            desc="dev offline",
        )

        # While Dev is offline: edit off_msg_edit, add ❤️ reaction to it, and delete off_msg_del!
        offline_edited_text = f"오프라인중-수정반영-{suffix}"
        _api_json(
            "PATCH",
            f"/api/channels/{ch_priv['id']}/messages/{off_msg_edit['id']}",
            hong_token,
            {"content": offline_edited_text},
        )
        _api_json(
            "PUT",
            f"/api/channels/{ch_priv['id']}/messages/{off_msg_edit['id']}/reactions",
            hong_token,
            {"emoji": "❤️"},
        )
        _api_json(
            "DELETE",
            f"/api/channels/{ch_priv['id']}/messages/{off_msg_del['id']}",
            hong_token,
        )

        # Bring Dev back online -> automatic reconnect resync recovers edit, reaction, and delete!
        await b_dev.set_offline(False)
        await b_dev.wait_for(
            "document.querySelector('.chat-connection-status.connected') !== null",
            timeout=15.0,
            desc="dev reconnected",
        )
        await b_dev.wait_for(
            f"""(() => {{
              const editedOk = Array.from(document.querySelectorAll('.chat-message-content')).some(el => el.textContent === {json.dumps(offline_edited_text)});
              const reactionOk = document.querySelector('button[aria-label="❤️ 리액션 1개"]') !== null;
              const deletedHidden = !document.body.textContent.includes({json.dumps(f'오프라인전-삭제대상-{suffix}')});
              return editedOk && reactionOk && deletedHidden;
            }})()""",
            timeout=12.0,
            desc="dev recovered offline edit/reaction/delete on reconnect",
        )
        print("[6] Offline edit/delete/reaction -> reconnect resync PASS")

        # 7. Kick Dev -> Dev receives ZERO subsequent edit/reaction/reply events
        _api_json("DELETE", f"/api/channels/{ch_priv['id']}/members/2", hong_token)
        await b_dev.wait_for(
            "document.querySelector('.chat-banner-notice') !== null",
            desc="dev notified of kick",
        )
        post_kick_edit = f"강퇴후-수정기밀-{suffix}"
        _api_json(
            "PATCH",
            f"/api/channels/{ch_priv['id']}/messages/{off_msg_edit['id']}",
            hong_token,
            {"content": post_kick_edit},
        )
        await asyncio.sleep(0.5)
        dev_leaked = await b_dev.eval(
            f"document.body.textContent.includes({json.dumps(post_kick_edit)})"
        )
        assert not dev_leaked, "Kicked user received post-kick edited content!"
        print("[7] Kicked user isolation for advanced events PASS")

        # 8. Light / Dark Mode, Logout & 0 console exceptions
        await b_hong.eval("(document.querySelector('.relay-login-theme').click(), true)")
        await b_hong.wait_for(
            "document.documentElement.dataset.theme === 'dark'", desc="dark mode"
        )
        await b_hong.eval("(document.querySelector('.relay-login-theme').click(), true)")
        await b_hong.wait_for(
            "document.documentElement.dataset.theme === 'light'", desc="light mode"
        )

        await b_dev.eval(
            """(() => {
              const btn = Array.from(document.querySelectorAll('.main-header button')).find(b => b.textContent.includes('로그아웃'));
              btn.click();
              return true;
            })()"""
        )
        await b_dev.wait_for(
            "window.location.pathname === '/login'", desc="dev logged out"
        )

        for b in (b_hong, b_dev, b_admin):
            assert not b.page_exceptions, f"[{b.name}] Unhandled exceptions: {b.page_exceptions}"

        print("[8] Light/Dark mode, logout & 0 console exceptions PASS")
        print("ALL DAY 25 CHAT ADVANCED E2E SCENARIOS PASSED!")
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
                db.commit()


if __name__ == "__main__":
    asyncio.run(run_chat_advanced_e2e())
