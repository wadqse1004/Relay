from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import threading
import unittest

from fastapi import HTTPException
import sqlalchemy as sa

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.schemas.approval import (
    ApprovalActionRequest,
    ApprovalDocumentCreate,
    ApprovalLineCreate,
)
from app.schemas.leave import LeaveRequestCreate
from app.services import approval_service, leave_service


class ApprovalAndLeaveConcurrencyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.created_doc_ids: list[int] = []
        cls.created_user_ids: list[int] = []

        with SessionLocal() as db:
            cls.annual_leave_type_id = int(
                db.execute(
                    sa.text(
                        "SELECT cc.id FROM common_codes cc "
                        "JOIN code_groups cg ON cg.id = cc.group_id "
                        "WHERE cg.code = 'LEAVE_TYPE' AND cc.code = 'ANNUAL'"
                    )
                ).scalar()
            )
            cls.non_leave_doc_type_id = int(
                db.execute(
                    sa.text(
                        "SELECT cc.id FROM common_codes cc "
                        "JOIN code_groups cg ON cg.id = cc.group_id "
                        "WHERE cg.code = 'APPROVAL_DOCUMENT_TYPE' AND cc.code <> 'LEAVE' "
                        "LIMIT 1"
                    )
                ).scalar()
                or db.execute(
                    sa.text(
                        "SELECT cc.id FROM common_codes cc "
                        "JOIN code_groups cg ON cg.id = cc.group_id "
                        "WHERE cg.code = 'APPROVAL_DOCUMENT_TYPE' LIMIT 1"
                    )
                ).scalar()
            )
            cls.approved_status_id = int(
                db.execute(
                    sa.text(
                        "SELECT cc.id FROM common_codes cc "
                        "JOIN code_groups cg ON cg.id = cc.group_id "
                        "WHERE cg.code = 'APPROVAL_STATUS' AND cc.code = 'APPROVED'"
                    )
                ).scalar()
            )
            cls.rejected_status_id = int(
                db.execute(
                    sa.text(
                        "SELECT cc.id FROM common_codes cc "
                        "JOIN code_groups cg ON cg.id = cc.group_id "
                        "WHERE cg.code = 'APPROVAL_STATUS' AND cc.code = 'REJECTED'"
                    )
                ).scalar()
            )
            cls.pending_status_id = int(
                db.execute(
                    sa.text(
                        "SELECT cc.id FROM common_codes cc "
                        "JOIN code_groups cg ON cg.id = cc.group_id "
                        "WHERE cg.code = 'APPROVAL_STATUS' AND cc.code = 'PENDING'"
                    )
                ).scalar()
            )

    @classmethod
    def tearDownClass(cls) -> None:
        with SessionLocal() as db:
            if cls.created_doc_ids:
                db.execute(
                    sa.text(
                        "DELETE FROM leave_requests WHERE approval_document_id = ANY(:ids)"
                    ),
                    {"ids": cls.created_doc_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM approval_histories WHERE approval_document_id = ANY(:ids)"
                    ),
                    {"ids": cls.created_doc_ids},
                )
                db.execute(
                    sa.text(
                        "DELETE FROM approval_lines WHERE approval_document_id = ANY(:ids)"
                    ),
                    {"ids": cls.created_doc_ids},
                )
                db.execute(
                    sa.text("DELETE FROM approval_documents WHERE id = ANY(:ids)"),
                    {"ids": cls.created_doc_ids},
                )
            if cls.created_user_ids:
                db.execute(
                    sa.text("DELETE FROM leave_balances WHERE user_id = ANY(:ids)"),
                    {"ids": cls.created_user_ids},
                )
                db.execute(
                    sa.text("DELETE FROM users WHERE id = ANY(:ids)"),
                    {"ids": cls.created_user_ids},
                )
            db.commit()

    def _create_temp_employee_with_balance(
        self,
        suffix: str,
        total_days: Decimal,
        remaining_days: Decimal,
    ) -> int:
        with SessionLocal() as db:
            uid = int(
                db.execute(
                    sa.text(
                        "INSERT INTO users (employee_no, email, password_hash, name, department_id, is_active) "
                        "VALUES (:emp, :email, :pw, :name, 3, TRUE) RETURNING id"
                    ),
                    {
                        "emp": f"CONC{suffix}",
                        "email": f"conc_{suffix.lower()}@relay.local",
                        "pw": hash_password("testpass123"),
                        "name": f"동시성테스트{suffix}",
                    },
                ).scalar()
            )
            used_days = total_days - remaining_days
            db.execute(
                sa.text(
                    "INSERT INTO leave_balances (user_id, year, total_days, used_days, remaining_days, created_by, updated_by) "
                    "VALUES (:uid, 2026, :total, :used, :rem, :uid, :uid)"
                ),
                {
                    "uid": uid,
                    "total": total_days,
                    "used": used_days,
                    "rem": remaining_days,
                },
            )
            db.commit()
            self.created_user_ids.append(uid)
            return uid

    def _create_leave_doc(
        self,
        user_id: int,
        days: Decimal,
        approver_ids: list[int],
        day_of_month: int = 20,
    ) -> int:
        with SessionLocal() as db:
            leave_req = leave_service.create_leave_request(
                db=db,
                user_id=user_id,
                request=LeaveRequestCreate(
                    leave_type_id=self.annual_leave_type_id,
                    start_date=date(2026, 12, day_of_month),
                    end_date=date(2026, 12, day_of_month),
                    days=days,
                    reason=f"동시성 테스트 ({days}일)",
                    approver_ids=approver_ids,
                ),
            )
            doc_id = int(leave_req.approval_document_id)
            self.created_doc_ids.append(doc_id)
            return doc_id

    def test_01_parallel_duplicate_approve_same_document(self) -> None:
        uid = self._create_temp_employee_with_balance("DUP1", Decimal("10.00"), Decimal("5.00"))
        doc_id = self._create_leave_doc(uid, Decimal("1.00"), [1])

        workers = 5
        barrier = threading.Barrier(workers)

        def worker(_idx: int) -> tuple[bool, int]:
            with SessionLocal() as db:
                barrier.wait(timeout=5)
                try:
                    approval_service.approve_document(
                        db=db,
                        document_id=doc_id,
                        approver_id=1,
                        request=ApprovalActionRequest(comment="동시 승인"),
                    )
                    return True, 200
                except HTTPException as exc:
                    return False, exc.status_code

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(worker, range(workers)))

        successes = [r for r in results if r[0]]
        failures = [r for r in results if not r[0]]

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), workers - 1)
        self.assertTrue(all(code == 400 for _, code in failures))

        # 연차 정확히 1일만 차감 + APPROVE 이력 정확히 1건
        with SessionLocal() as db:
            rem = db.execute(
                sa.text("SELECT remaining_days FROM leave_balances WHERE user_id = :uid AND year = 2026"),
                {"uid": uid},
            ).scalar()
            approve_history_cnt = db.execute(
                sa.text(
                    "SELECT count(*) FROM approval_histories ah "
                    "JOIN common_codes cc ON cc.id = ah.action_id "
                    "WHERE ah.approval_document_id = :doc_id AND cc.code = 'APPROVE'"
                ),
                {"doc_id": doc_id},
            ).scalar()
            self.assertEqual(rem, Decimal("4.00"))
            self.assertEqual(approve_history_cnt, 1)

    def test_02_parallel_approve_and_reject_same_document(self) -> None:
        uid = self._create_temp_employee_with_balance("RACE2", Decimal("10.00"), Decimal("5.00"))
        doc_id = self._create_leave_doc(uid, Decimal("1.00"), [1])

        barrier = threading.Barrier(2)

        def run_action(action: str) -> tuple[str, bool, int]:
            with SessionLocal() as db:
                barrier.wait(timeout=5)
                try:
                    if action == "approve":
                        approval_service.approve_document(
                            db=db,
                            document_id=doc_id,
                            approver_id=1,
                            request=ApprovalActionRequest(comment="동시 승인"),
                        )
                    else:
                        approval_service.reject_document(
                            db=db,
                            document_id=doc_id,
                            approver_id=1,
                            request=ApprovalActionRequest(comment="동시 반려"),
                        )
                    return action, True, 200
                except HTTPException as exc:
                    return action, False, exc.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run_action, ["approve", "reject"]))

        successes = [r for r in results if r[1]]
        failures = [r for r in results if not r[1]]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][2], 400)

        winner = successes[0][0]
        with SessionLocal() as db:
            doc_status = db.execute(
                sa.text("SELECT status_id FROM approval_documents WHERE id = :id"),
                {"id": doc_id},
            ).scalar()
            rem = db.execute(
                sa.text("SELECT remaining_days FROM leave_balances WHERE user_id = :uid AND year = 2026"),
                {"uid": uid},
            ).scalar()
            acted_history_cnt = db.execute(
                sa.text(
                    "SELECT count(*) FROM approval_histories ah "
                    "JOIN common_codes cc ON cc.id = ah.action_id "
                    "WHERE ah.approval_document_id = :doc_id AND cc.code IN ('APPROVE','REJECT')"
                ),
                {"doc_id": doc_id},
            ).scalar()

            self.assertEqual(acted_history_cnt, 1)
            if winner == "approve":
                self.assertEqual(doc_status, self.approved_status_id)
                self.assertEqual(rem, Decimal("4.00"))
            else:
                self.assertEqual(doc_status, self.rejected_status_id)
                self.assertEqual(rem, Decimal("5.00"))

    def test_03_parallel_final_approval_of_two_leave_docs_prevents_negative_balance(self) -> None:
        # 잔여 연차 1.5일인 사용자가 1.0일짜리 연차 문서 2건을 상신 -> 동시 최종 승인
        uid = self._create_temp_employee_with_balance("MULTI3", Decimal("5.00"), Decimal("1.50"))
        doc_a = self._create_leave_doc(uid, Decimal("1.00"), [1], day_of_month=21)
        doc_b = self._create_leave_doc(uid, Decimal("1.00"), [1], day_of_month=22)

        barrier = threading.Barrier(2)

        def approve_one(doc_id: int) -> tuple[int, bool, int]:
            with SessionLocal() as db:
                barrier.wait(timeout=5)
                try:
                    approval_service.approve_document(
                        db=db,
                        document_id=doc_id,
                        approver_id=1,
                        request=ApprovalActionRequest(comment="동시 최종 승인"),
                    )
                    return doc_id, True, 200
                except HTTPException as exc:
                    return doc_id, False, exc.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(approve_one, [doc_a, doc_b]))

        successes = [r for r in results if r[1]]
        failures = [r for r in results if not r[1]]

        # 정확히 1건만 최종 승인되고 나머지 1건은 잔여 연차 부족(400)으로 전체 롤백
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0][2], 400)

        succeeded_doc = successes[0][0]
        failed_doc = failures[0][0]

        with SessionLocal() as db:
            rem = db.execute(
                sa.text("SELECT remaining_days FROM leave_balances WHERE user_id = :uid AND year = 2026"),
                {"uid": uid},
            ).scalar()
            self.assertEqual(rem, Decimal("0.50"))
            self.assertGreaterEqual(rem, Decimal("0.00"))

            succ_status = db.execute(
                sa.text("SELECT status_id FROM approval_documents WHERE id = :id"),
                {"id": succeeded_doc},
            ).scalar()
            fail_status = db.execute(
                sa.text("SELECT status_id FROM approval_documents WHERE id = :id"),
                {"id": failed_doc},
            ).scalar()
            fail_approve_histories = db.execute(
                sa.text(
                    "SELECT count(*) FROM approval_histories ah "
                    "JOIN common_codes cc ON cc.id = ah.action_id "
                    "WHERE ah.approval_document_id = :id AND cc.code = 'APPROVE'"
                ),
                {"id": failed_doc},
            ).scalar()

            self.assertEqual(succ_status, self.approved_status_id)
            self.assertEqual(fail_status, self.pending_status_id)
            self.assertEqual(fail_approve_histories, 0)

    def test_04_sequence_rejection_blocks_second_approver_and_over_deduction(self) -> None:
        uid = self._create_temp_employee_with_balance("SEQ4", Decimal("2.00"), Decimal("1.00"))

        # 잔여 연차(1.0) 초과 신청(2.0) 차단
        with SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                leave_service.create_leave_request(
                    db=db,
                    user_id=uid,
                    request=LeaveRequestCreate(
                        leave_type_id=self.annual_leave_type_id,
                        start_date=date(2026, 12, 23),
                        end_date=date(2026, 12, 24),
                        days=Decimal("2.00"),
                        reason="초과 신청",
                        approver_ids=[1, 2],
                    ),
                )
            self.assertEqual(ctx.exception.status_code, 400)

        doc_id = self._create_leave_doc(uid, Decimal("1.00"), [1, 2], day_of_month=23)

        # 1차 결재 전 2차 결재자 반려 시도 -> 400
        with SessionLocal() as db:
            with self.assertRaises(HTTPException) as ctx:
                approval_service.reject_document(
                    db=db,
                    document_id=doc_id,
                    approver_id=2,
                    request=ApprovalActionRequest(comment="선반려 시도"),
                )
            self.assertEqual(ctx.exception.status_code, 400)

        # 1차 결재자가 반려
        with SessionLocal() as db:
            approval_service.reject_document(
                db=db,
                document_id=doc_id,
                approver_id=1,
                request=ApprovalActionRequest(comment="1차 반려"),
            )

        # 반려된 문서는 2차 결재자 결재함에 노출되지 않으며 직접 승인/반려 시 400 차단
        with SessionLocal() as db:
            inbox = approval_service.get_approval_inbox(db=db, approver_id=2)
            self.assertFalse(any(item["document_id"] == doc_id for item in inbox))

            with self.assertRaises(HTTPException) as ctx:
                approval_service.approve_document(
                    db=db,
                    document_id=doc_id,
                    approver_id=2,
                    request=ApprovalActionRequest(comment="반려 문서 승인 시도"),
                )
            self.assertEqual(ctx.exception.status_code, 400)

    def test_05_non_leave_approval_document_final_approval(self) -> None:
        with SessionLocal() as db:
            doc = approval_service.create_approval_document(
                db=db,
                requester_id=3,
                request=ApprovalDocumentCreate(
                    document_type_id=self.non_leave_doc_type_id,
                    title="비-휴가 일반 결재 테스트",
                    approvers=[ApprovalLineCreate(approver_id=1, sequence=1)],
                ),
            )
            doc_id = int(doc.id)
            self.created_doc_ids.append(doc_id)

        with SessionLocal() as db:
            approved = approval_service.approve_document(
                db=db,
                document_id=doc_id,
                approver_id=1,
                request=ApprovalActionRequest(comment="일반 결재 최종 승인"),
            )
            self.assertEqual(approved.status_id, self.approved_status_id)
            self.assertIsNotNone(approved.completed_at)


if __name__ == "__main__":
    unittest.main()
