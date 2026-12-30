from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text

from app.core.database import SessionLocal
from app.schemas.channel import ChannelCreate
from app.schemas.mention import MentionInput
from app.schemas.message import MessageCreate, MessageUpdate, ThreadReplyCreate
from app.services import (
    channel_service,
    mention_service,
    message_service,
    notification_service,
    user_service,
)


class UatFeedbackRegressionTests(unittest.TestCase):
    """
    Day 28-A UAT-001 ~ UAT-006 Backend 회귀 테스트:
    - UAT-001: 스레드 답글 작성/동시 작성/삭제 시 authoritative parent_reply_count 및 DB 정합성
    - UAT-002: 채팅 멘션 대상 검색·수신자 계산(USER/DEPARTMENT/ALL), 채널 OWNER/ADMIN @all 권한,
               PRIVATE 격리(원문 비노출), 수정 시 재알림 미발송, 트랜잭션 롤백 정합성
    - UAT-003: 사용자 디렉터리(GET /api/users/directory) 개인정보 미노출 및 역할/부서 반환
    - UAT-005: 읽음/미읽음(본인/삭제/스레드 제외) 정합성
    """

    def setUp(self) -> None:
        self.created_channel_ids: list[int] = []

    def tearDown(self) -> None:
        with SessionLocal() as db:
            if self.created_channel_ids:
                db.execute(
                    text(
                        "DELETE FROM notifications WHERE entity_type = 'CHAT_MESSAGE' "
                        "AND entity_id IN (SELECT id FROM messages WHERE channel_id = ANY(:cids))"
                    ),
                    {"cids": self.created_channel_ids},
                )
                db.execute(
                    text(
                        "UPDATE channel_members SET last_read_message_id = NULL "
                        "WHERE channel_id = ANY(:cids)"
                    ),
                    {"cids": self.created_channel_ids},
                )
                db.execute(
                    text(
                        "DELETE FROM message_reactions WHERE message_id IN "
                        "(SELECT id FROM messages WHERE channel_id = ANY(:cids))"
                    ),
                    {"cids": self.created_channel_ids},
                )
                db.execute(
                    text("DELETE FROM messages WHERE channel_id = ANY(:cids)"),
                    {"cids": self.created_channel_ids},
                )
                db.execute(
                    text("DELETE FROM channel_members WHERE channel_id = ANY(:cids)"),
                    {"cids": self.created_channel_ids},
                )
                db.execute(
                    text("DELETE FROM channels WHERE id = ANY(:cids)"),
                    {"cids": self.created_channel_ids},
                )
                db.commit()

    def test_01_thread_reply_authoritative_parent_reply_count_and_concurrency(self) -> None:
        with SessionLocal() as db:
            ch = channel_service.create_channel(
                db=db,
                creator_id=1,
                request=ChannelCreate(
                    name="uat001-thread-count-test",
                    channel_type="PUBLIC",
                    member_ids=[2, 3],
                ),
            )
            cid = ch["id"]
            self.created_channel_ids.append(cid)

            parent = message_service.create_message(
                db=db,
                channel_id=cid,
                sender_id=1,
                request=MessageCreate(content="부모 메시지"),
            )
            pid = parent["id"]

            # 1개 답글 작성 -> authoritative parent_reply_count == 1
            r1 = message_service.create_thread_reply(
                db=db,
                channel_id=cid,
                parent_message_id=pid,
                sender_id=2,
                request=ThreadReplyCreate(content="첫 번째 답글"),
            )
            self.assertEqual(r1["parent_reply_count"], 1)

            # 동시 답글 4개 병렬 작성 -> DB 총 5개, 최종 reply_count == 5
            def _post_reply(idx: int) -> dict:
                with SessionLocal() as worker_db:
                    return message_service.create_thread_reply(
                        db=worker_db,
                        channel_id=cid,
                        parent_message_id=pid,
                        sender_id=3 if idx % 2 == 0 else 2,
                        request=ThreadReplyCreate(content=f"동시 답글 {idx}"),
                    )

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(_post_reply, range(4)))
            self.assertEqual(len(results), 4)

            replies_page = message_service.get_thread_replies(
                db=db,
                channel_id=cid,
                parent_message_id=pid,
                viewer_id=1,
            )
            self.assertEqual(len(replies_page["items"]), 5)
            self.assertEqual(replies_page["parent_message"]["reply_count"], 5)

            # 답글 1개 삭제 -> parent_reply_count == 4, 반복 삭제 멱등 -> 여전히 4
            deleted = message_service.delete_message(
                db=db,
                channel_id=cid,
                message_id=r1["id"],
                actor_id=2,
            )
            self.assertEqual(deleted["parent_reply_count"], 4)
            deleted_again = message_service.delete_message(
                db=db,
                channel_id=cid,
                message_id=r1["id"],
                actor_id=2,
            )
            self.assertEqual(deleted_again["parent_reply_count"], 4)

    def test_02_chat_mention_targets_permissions_and_private_isolation(self) -> None:
        with SessionLocal() as db:
            # 비공개 채널: 관리자(1, OWNER) + 김개발(2, MEMBER). 홍길동(3)은 비멤버!
            ch = channel_service.create_channel(
                db=db,
                creator_id=1,
                request=ChannelCreate(
                    name="uat002-private-mention",
                    channel_type="PRIVATE",
                    member_ids=[2],
                ),
            )
            cid = ch["id"]
            self.created_channel_ids.append(cid)

            # 1) 비멤버 홍길동(3)은 멘션 대상 조회 403 차단
            with self.assertRaises(HTTPException) as ctx_non_member:
                mention_service.search_channel_mention_targets(
                    db=db, channel_id=cid, current_user_id=3
                )
            self.assertEqual(ctx_non_member.exception.status_code, 403)

            # 2) OWNER(1)는 @all + 채널 멤버(2)만 조회 (비멤버 3 미노출, 자기 자신 1 제외)
            owner_targets = mention_service.search_channel_mention_targets(
                db=db, channel_id=cid, current_user_id=1
            )
            self.assertTrue(any(t["target_type"] == "ALL" for t in owner_targets))
            user_target_ids = {
                t["target_id"] for t in owner_targets if t["target_type"] == "USER"
            }
            self.assertEqual(user_target_ids, {2})
            self.assertNotIn(3, user_target_ids)
            self.assertNotIn(1, user_target_ids)

            # 3) 일반 MEMBER(2)는 @all 미노출
            member_targets = mention_service.search_channel_mention_targets(
                db=db, channel_id=cid, current_user_id=2
            )
            self.assertFalse(any(t["target_type"] == "ALL" for t in member_targets))

            # 4) 일반 MEMBER(2)가 @all 직접 전송 시 403 차단
            with self.assertRaises(HTTPException) as ctx_all_forbidden:
                message_service.create_message(
                    db=db,
                    channel_id=cid,
                    sender_id=2,
                    request=MessageCreate(
                        content="@all 무단 멘션",
                        mentions=[MentionInput(target_type="ALL")],
                    ),
                )
            self.assertEqual(ctx_all_forbidden.exception.status_code, 403)

            # 5) 비멤버 홍길동(3)을 USER 멘션 지정 시 400 차단 (정보 노출 방지)
            with self.assertRaises(HTTPException) as ctx_non_member_target:
                message_service.create_message(
                    db=db,
                    channel_id=cid,
                    sender_id=1,
                    request=MessageCreate(
                        content="@홍길동 비멤버 멘션 시도",
                        mentions=[MentionInput(target_type="USER", target_id=3)],
                    ),
                )
            self.assertEqual(ctx_non_member_target.exception.status_code, 400)

            # 6) OWNER(1)가 @all + 중복 USER(2) 전송 -> 김개발(2)에게만 1건 CHAT_MENTION 알림 생성, 본문 미노출!
            secret_body = "비공개_기밀_내용_12345 @all @김개발"
            msg = message_service.create_message(
                db=db,
                channel_id=cid,
                sender_id=1,
                request=MessageCreate(
                    content=secret_body,
                    mentions=[
                        MentionInput(target_type="ALL"),
                        MentionInput(target_type="USER", target_id=2),
                    ],
                ),
            )
            self.assertEqual(msg["mentioned_user_ids"], [2])

            dev_notifs = notification_service.get_notifications(
                db=db, recipient_id=2, limit=20
            )
            matching = [
                n for n in dev_notifs
                if n["entity_type"] == "CHAT_MESSAGE" and n["entity_id"] == msg["id"]
            ]
            self.assertEqual(len(matching), 1)
            self.assertEqual(matching[0]["notification_type"], "CHAT_MENTION")
            self.assertEqual(matching[0]["channel_id"], cid)
            self.assertIsNone(matching[0]["parent_message_id"])
            self.assertNotIn("비공개_기밀_내용_12345", matching[0]["message"])

            # 7) 스레드 답글 멘션 -> parent_message_id 포함 확인
            reply = message_service.create_thread_reply(
                db=db,
                channel_id=cid,
                parent_message_id=msg["id"],
                sender_id=2,
                request=ThreadReplyCreate(
                    content="@시스템관리자 스레드 확인 부탁",
                    mentions=[MentionInput(target_type="USER", target_id=1)],
                ),
            )
            admin_notifs = notification_service.get_notifications(
                db=db, recipient_id=1, limit=20
            )
            thread_notifs = [
                n for n in admin_notifs
                if n["entity_type"] == "CHAT_MESSAGE" and n["entity_id"] == reply["id"]
            ]
            self.assertEqual(len(thread_notifs), 1)
            self.assertEqual(thread_notifs[0]["channel_id"], cid)
            self.assertEqual(thread_notifs[0]["parent_message_id"], msg["id"])

            # 8) 메시지 수정 시 재알림 미발송 (승인된 정책)
            before_count = len(
                notification_service.get_notifications(db=db, recipient_id=2, limit=50)
            )
            message_service.update_message(
                db=db,
                channel_id=cid,
                message_id=msg["id"],
                actor_id=1,
                request=MessageUpdate(content="수정된 메시지 @김개발"),
            )
            after_count = len(
                notification_service.get_notifications(db=db, recipient_id=2, limit=50)
            )
            self.assertEqual(before_count, after_count)

    def test_03_chat_mention_notification_failure_rolls_back_message_transaction(self) -> None:
        with SessionLocal() as db:
            ch = channel_service.create_channel(
                db=db,
                creator_id=1,
                request=ChannelCreate(
                    name="uat002-rollback-test",
                    channel_type="PUBLIC",
                    member_ids=[2],
                ),
            )
            cid = ch["id"]
            self.created_channel_ids.append(cid)

            with patch.object(
                notification_service,
                "create_chat_mention_notifications",
                side_effect=RuntimeError("simulated notification db failure"),
            ):
                with self.assertRaises(HTTPException) as ctx:
                    message_service.create_message(
                        db=db,
                        channel_id=cid,
                        sender_id=1,
                        request=MessageCreate(
                            content="@김개발 롤백 검증",
                            mentions=[MentionInput(target_type="USER", target_id=2)],
                        ),
                    )
                self.assertEqual(ctx.exception.status_code, 500)

            # 롤백 확인: 메시지 0건!
            msgs = message_service.get_messages(
                db=db, channel_id=cid, viewer_id=1, limit=30
            )
            self.assertEqual(len(msgs["items"]), 0)

    def test_04_user_directory_excludes_sensitive_personal_fields(self) -> None:
        with SessionLocal() as db:
            directory = user_service.get_user_directory(db)
            self.assertGreaterEqual(len(directory), 3)
            for item in directory:
                self.assertIn("id", item)
                self.assertIn("employee_no", item)
                self.assertIn("name", item)
                self.assertIn("department_name", item)
                self.assertIn("roles", item)
                self.assertTrue(item["is_active"])
                # 민감/불필요 개인정보 미포함 확인
                self.assertNotIn("password_hash", item)
                self.assertNotIn("birth_date", item)
                self.assertNotIn("email", item)
                self.assertNotIn("manager_id", item)


if __name__ == "__main__":
    unittest.main()
