from datetime import date, datetime, timedelta
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import text

from app.core.database import SessionLocal
from app.models.message import Message
from app.repositories import (
    approval_repository,
    channel_repository,
    message_repository,
    user_repository,
)
from app.schemas.approval import ApprovalDocumentCreate, ApprovalLineCreate
from app.schemas.channel import ChannelCreate
from app.schemas.leave import LeaveRequestCreate
from app.services import (
    approval_service,
    channel_service,
    leave_service,
    message_service,
)


class StabilizationAndSecurityTests(unittest.TestCase):
    """
    Day 28 안정화·보안·데이터 정합성 회귀 테스트:
    1. approval_service 내부 예외 발생 시 HTTP 500 응답에 원문 DB 예외/SQL 미노출
    2. leave_service 입력 검증(유효하지 않은 leave_type_id, 자기 자신 결재자, 비활성/미존재 결재자 -> 400)
    3. 채팅 5건 초과의 커밋 순서 역전(out-of-order commit) 상황에서 최신 윈도우 authoritative 조회 정합성
    4. user_repository.find_active_user_ids 단일 배치 조회 정합성
    """

    def setUp(self) -> None:
        self.created_channel_ids: list[int] = []

    def tearDown(self) -> None:
        with SessionLocal() as db:
            if self.created_channel_ids:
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

    def test_01_approval_create_internal_error_does_not_leak_exception_detail(self) -> None:
        secret_err = "SECRET_SQL_DETAIL: relation approval_documents column secret_token"
        with SessionLocal() as db, patch.object(
            approval_repository,
            "add_document",
            side_effect=RuntimeError(secret_err),
        ):
            req = ApprovalDocumentCreate(
                document_type_id=1,
                title="에러 마스킹 테스트",
                approvers=[ApprovalLineCreate(approver_id=2, sequence=1)],
            )
            with self.assertRaises(HTTPException) as ctx:
                approval_service.create_approval_document(
                    db=db,
                    requester_id=3,
                    request=req,
                )
            self.assertEqual(ctx.exception.status_code, 500)
            detail = str(ctx.exception.detail)
            self.assertNotIn("SECRET_SQL_DETAIL", detail)
            self.assertIn("결재문서 생성 처리 중 오류", detail)

    def test_02_leave_request_input_validation_blocks_invalid_type_and_self_approver(self) -> None:
        target_day = date.today() + timedelta(days=10)
        with SessionLocal() as db:
            # 1) 자기 자신(홍길동 id=3)을 결재자로 지정 -> 400
            with self.assertRaises(HTTPException) as ctx_self:
                leave_service.create_leave_request(
                    db=db,
                    user_id=3,
                    request=LeaveRequestCreate(
                        leave_type_id=1,
                        start_date=target_day,
                        end_date=target_day,
                        days=1,
                        reason="셀프 결재 시도",
                        approver_ids=[3, 2],
                    ),
                )
            self.assertEqual(ctx_self.exception.status_code, 400)

            # 2) 미존재 결재자 ID -> 400 (FK 500이 아닌 400)
            with self.assertRaises(HTTPException) as ctx_missing:
                leave_service.create_leave_request(
                    db=db,
                    user_id=3,
                    request=LeaveRequestCreate(
                        leave_type_id=1,
                        start_date=target_day,
                        end_date=target_day,
                        days=1,
                        reason="미존재 결재자",
                        approver_ids=[999999],
                    ),
                )
            self.assertEqual(ctx_missing.exception.status_code, 400)

            # 3) 유효하지 않은 leave_type_id -> 400 (FK 500이 아닌 400)
            with self.assertRaises(HTTPException) as ctx_type:
                leave_service.create_leave_request(
                    db=db,
                    user_id=3,
                    request=LeaveRequestCreate(
                        leave_type_id=999999,
                        start_date=target_day,
                        end_date=target_day,
                        days=1,
                        reason="잘못된 휴가 유형",
                        approver_ids=[2, 1],
                    ),
                )
            self.assertEqual(ctx_type.exception.status_code, 400)

    def test_03_chat_authoritative_latest_window_recovers_beyond_5_commit_inversions(self) -> None:
        """
        Day 28 Section 5.2:
        5건 초과의 커밋 순서 역전(예: T0 시각의 메시지가 T1~T8보다 늦게 커밋되어 ID가 더 큰 경우)에서
        단순 overlap=5 after_id만으로는 T0 메시지를 놓칠 수 있지만,
        authoritative 최신 페이지(limit=30) 조회를 결합하면 영구 누락 없이 복구됨을 검증한다.
        """
        with SessionLocal() as db:
            ch = channel_service.create_channel(
                db=db,
                creator_id=1,
                request=ChannelCreate(
                    name="day28-cursor-inversion-test",
                    channel_type="PUBLIC",
                    member_ids=[2],
                ),
            )
            channel_id = ch["id"]
            self.created_channel_ids.append(channel_id)

            text_type = channel_repository.find_common_code(db, "MESSAGE_TYPE", "TEXT")
            self.assertIsNotNone(text_type)

            base_time = datetime(2026, 12, 27, 12, 0, 0)
            early_committed_ids: list[int] = []
            for idx in range(1, 9):
                ts = base_time + timedelta(seconds=idx)
                m = Message(
                    channel_id=channel_id,
                    sender_id=1,
                    message_type_id=text_type.id,
                    content=f"msg-T{idx}",
                    parent_message_id=None,
                    is_edited=False,
                    is_deleted=False,
                    is_active=True,
                    created_by=1,
                    created_at=ts,
                    updated_by=1,
                    updated_at=ts,
                )
                message_repository.add_message(db, m)
                early_committed_ids.append(m.id)
            db.commit()

            late_ts = base_time - timedelta(seconds=5)
            late_msg = Message(
                channel_id=channel_id,
                sender_id=1,
                message_type_id=text_type.id,
                content="msg-T0-late-commit",
                parent_message_id=None,
                is_edited=False,
                is_deleted=False,
                is_active=True,
                created_by=1,
                created_at=late_ts,
                updated_by=1,
                updated_at=late_ts,
            )
            message_repository.add_message(db, late_msg)
            db.commit()
            late_id = late_msg.id

            # 1) 기존 방식(overlap=5 앵커 = T3 기준 after_id)만 쓰면 7건 역전 메시지 T0가 누락됨을 재현
            anchor_id = early_committed_ids[2]
            after_only = message_service.get_messages(
                db=db,
                channel_id=channel_id,
                viewer_id=2,
                limit=30,
                after_id=anchor_id,
            )
            after_only_ids = {item["id"] for item in after_only["items"]}
            self.assertNotIn(late_id, after_only_ids)

            # 2) Day 28 개선 방식(최신 페이지 authoritative 조회)은 7건 역전 메시지도 누락 없이 포함!
            latest_window = message_service.get_messages(
                db=db,
                channel_id=channel_id,
                viewer_id=2,
                limit=30,
            )
            latest_ids = {item["id"] for item in latest_window["items"]}
            self.assertIn(late_id, latest_ids)
            for mid in early_committed_ids:
                self.assertIn(mid, latest_ids)
            self.assertEqual(latest_window["items"][0]["id"], late_id)

    def test_04_batch_active_user_ids_query_eliminates_n_plus_one(self) -> None:
        with SessionLocal() as db:
            found = user_repository.find_active_user_ids(db, {1, 2, 3, 999999})
            self.assertEqual(found, {1, 2, 3})
            self.assertEqual(user_repository.find_active_user_ids(db, set()), set())


if __name__ == "__main__":
    unittest.main()
