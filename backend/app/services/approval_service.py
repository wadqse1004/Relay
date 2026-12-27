from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.approval_document import ApprovalDocument
from app.models.approval_history import ApprovalHistory
from app.models.approval_line import ApprovalLine
from app.repositories import approval_repository
from app.repositories.approval_repository import (
    add_history,
    find_common_code_id,
    find_document_for_update,
    find_document_lines_for_update,
    find_inbox_documents,
)
from app.repositories.leave_repository import (
    deduct_leave_balance_atomically,
    find_leave_balance_for_update,
    find_leave_request_by_document_id,
)
from app.schemas.approval import (
    ApprovalActionRequest,
    ApprovalDocumentCreate,
)


def create_approval_document(
    db: Session,
    requester_id: int,
    request: ApprovalDocumentCreate,
) -> ApprovalDocument:
    try:
        pending_status_id = approval_repository.find_common_code_id(
            db,
            "APPROVAL_STATUS",
            "PENDING",
        )

        waiting_line_status_id = approval_repository.find_common_code_id(
            db,
            "APPROVAL_LINE_STATUS",
            "WAITING",
        )

        submit_action_id = approval_repository.find_common_code_id(
            db,
            "APPROVAL_ACTION",
            "SUBMIT",
        )

        if (
            pending_status_id is None
            or waiting_line_status_id is None
            or submit_action_id is None
        ):
            raise HTTPException(
                status_code=500,
                detail="Approval common code not found",
            )

        now = datetime.now()
        document_no = f"APV-{now:%Y%m%d}-{uuid4().hex[:8].upper()}"

        document = ApprovalDocument(
            document_no=document_no,
            document_type_id=request.document_type_id,
            requester_id=requester_id,
            title=request.title,
            status_id=pending_status_id,
            submitted_at=now,
            created_by=requester_id,
            updated_by=requester_id,
            created_at=now,
            updated_at=now,
        )

        approval_repository.add_document(db, document)

        for approver in request.approvers:
            line = ApprovalLine(
                approval_document_id=document.id,
                approver_id=approver.approver_id,
                sequence=approver.sequence,
                status_id=waiting_line_status_id,
                created_by=requester_id,
                updated_by=requester_id,
                created_at=now,
                updated_at=now,
            )

            approval_repository.add_line(db, line)

        history = ApprovalHistory(
            approval_document_id=document.id,
            approval_line_id=None,
            actor_id=requester_id,
            action_id=submit_action_id,
            comment="결재문서 상신",
            created_at=now,
        )

        approval_repository.add_history(db, history)

        db.commit()
        db.refresh(document)

        return document

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()

        print("CREATE APPROVAL ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="결재문서 생성 처리 중 오류가 발생했습니다.",
        )


def approve_document(
    db: Session,
    document_id: int,
    approver_id: int,
    request: ApprovalActionRequest,
):
    """
    동시성 제어 Lock 획득 순서:
      1. approval_documents (FOR UPDATE)
      2. approval_lines (sequence ASC, id ASC, FOR UPDATE)
      3. leave_balances (최종 승인 + 휴가 문서인 경우에만 FOR UPDATE + 조건부 UPDATE)
    """
    try:
        pending_document_status_id = find_common_code_id(
            db,
            "APPROVAL_STATUS",
            "PENDING",
        )
        waiting_status_id = find_common_code_id(
            db,
            "APPROVAL_LINE_STATUS",
            "WAITING",
        )
        approved_line_status_id = find_common_code_id(
            db,
            "APPROVAL_LINE_STATUS",
            "APPROVED",
        )
        approved_document_status_id = find_common_code_id(
            db,
            "APPROVAL_STATUS",
            "APPROVED",
        )
        approve_action_id = find_common_code_id(
            db,
            "APPROVAL_ACTION",
            "APPROVE",
        )

        # 1. 문서 Row Lock 획득
        document = find_document_for_update(db, document_id)

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="결재문서를 찾을 수 없습니다.",
            )

        # 2. 결재선 Row Lock 획득 (일관된 sequence ASC, id ASC 순서)
        lines = find_document_lines_for_update(db, document_id)
        line = next(
            (item for item in lines if item.approver_id == approver_id),
            None,
        )

        if line is None:
            raise HTTPException(
                status_code=403,
                detail="해당 결재문서의 결재 권한이 없습니다.",
            )

        if document.status_id != pending_document_status_id:
            raise HTTPException(
                status_code=400,
                detail="이미 완료된 결재문서입니다.",
            )

        if line.status_id != waiting_status_id:
            raise HTTPException(
                status_code=400,
                detail="이미 처리된 결재선입니다.",
            )

        has_previous_waiting = any(
            other.sequence < line.sequence
            and other.status_id == waiting_status_id
            for other in lines
        )

        if has_previous_waiting:
            raise HTTPException(
                status_code=400,
                detail="이전 결재자가 아직 처리하지 않았습니다.",
            )

        now = datetime.now()

        line.status_id = approved_line_status_id
        line.acted_at = now
        line.comment = request.comment
        line.updated_by = approver_id
        line.updated_at = now

        history = ApprovalHistory(
            approval_document_id=document.id,
            approval_line_id=line.id,
            actor_id=approver_id,
            action_id=approve_action_id,
            comment=request.comment,
            created_at=now,
        )

        add_history(db, history)
        db.flush()

        remaining_waiting = [
            other
            for other in lines
            if other.id != line.id and other.status_id == waiting_status_id
        ]

        if not remaining_waiting:
            document.status_id = approved_document_status_id
            document.completed_at = now
            document.updated_by = approver_id
            document.updated_at = now

            leave_request = find_leave_request_by_document_id(
                db=db,
                document_id=document_id,
            )

            if leave_request is not None:
                # 3. 연차 잔액 Row Lock 획득 + 조건부 원자 차감
                balance = find_leave_balance_for_update(
                    db=db,
                    user_id=leave_request.user_id,
                    year=leave_request.start_date.year,
                )

                if balance is None:
                    raise HTTPException(
                        status_code=400,
                        detail="연차 잔액 정보를 찾을 수 없습니다.",
                    )

                if balance.remaining_days < leave_request.days:
                    raise HTTPException(
                        status_code=400,
                        detail="잔여 연차가 부족합니다.",
                    )

                updated_rows = deduct_leave_balance_atomically(
                    db=db,
                    balance_id=balance.id,
                    days=leave_request.days,
                    updated_by=approver_id,
                    updated_at=now,
                )

                if updated_rows != 1:
                    raise HTTPException(
                        status_code=400,
                        detail="잔여 연차가 부족합니다.",
                    )

        db.commit()
        db.refresh(document)

        return document

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("APPROVE ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="결재 승인 처리 중 오류가 발생했습니다.",
        )


def reject_document(
    db: Session,
    document_id: int,
    approver_id: int,
    request: ApprovalActionRequest,
):
    """
    동시성 제어 Lock 획득 순서:
      1. approval_documents (FOR UPDATE)
      2. approval_lines (sequence ASC, id ASC, FOR UPDATE)
    """
    try:
        pending_document_status_id = find_common_code_id(
            db,
            "APPROVAL_STATUS",
            "PENDING",
        )
        waiting_status_id = find_common_code_id(
            db,
            "APPROVAL_LINE_STATUS",
            "WAITING",
        )
        rejected_line_status_id = find_common_code_id(
            db,
            "APPROVAL_LINE_STATUS",
            "REJECTED",
        )
        rejected_document_status_id = find_common_code_id(
            db,
            "APPROVAL_STATUS",
            "REJECTED",
        )
        reject_action_id = find_common_code_id(
            db,
            "APPROVAL_ACTION",
            "REJECT",
        )

        document = find_document_for_update(db, document_id)

        if document is None:
            raise HTTPException(
                status_code=404,
                detail="결재문서를 찾을 수 없습니다.",
            )

        lines = find_document_lines_for_update(db, document_id)
        line = next(
            (item for item in lines if item.approver_id == approver_id),
            None,
        )

        if line is None:
            raise HTTPException(
                status_code=403,
                detail="해당 결재문서의 결재 권한이 없습니다.",
            )

        if document.status_id != pending_document_status_id:
            raise HTTPException(
                status_code=400,
                detail="이미 완료된 결재문서입니다.",
            )

        if line.status_id != waiting_status_id:
            raise HTTPException(
                status_code=400,
                detail="이미 처리된 결재선입니다.",
            )

        has_previous_waiting = any(
            other.sequence < line.sequence
            and other.status_id == waiting_status_id
            for other in lines
        )

        if has_previous_waiting:
            raise HTTPException(
                status_code=400,
                detail="이전 결재자가 아직 처리하지 않았습니다.",
            )

        now = datetime.now()

        line.status_id = rejected_line_status_id
        line.acted_at = now
        line.comment = request.comment
        line.updated_by = approver_id
        line.updated_at = now

        document.status_id = rejected_document_status_id
        document.completed_at = now
        document.updated_by = approver_id
        document.updated_at = now

        history = ApprovalHistory(
            approval_document_id=document.id,
            approval_line_id=line.id,
            actor_id=approver_id,
            action_id=reject_action_id,
            comment=request.comment,
            created_at=now,
        )

        add_history(db, history)

        db.commit()
        db.refresh(document)

        return document

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("REJECT ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="결재 반려 처리 중 오류가 발생했습니다.",
        )


def get_approval_inbox(
    db: Session,
    approver_id: int,
):
    waiting_status_id = find_common_code_id(
        db,
        "APPROVAL_LINE_STATUS",
        "WAITING",
    )

    rows = find_inbox_documents(
        db=db,
        approver_id=approver_id,
        waiting_status_id=waiting_status_id,
    )

    return [
        {
            "document_id": document.id,
            "document_no": document.document_no,
            "title": document.title,
            "requester_id": document.requester_id,
            "requester_name": requester_name,
            "line_id": line.id,
            "sequence": line.sequence,
            "status_code": status_code,
            "status_name": status_name,
            "submitted_at": document.submitted_at,
            "leave_type_name": leave_type_name,
            "start_date": start_date,
            "end_date": end_date,
            "days": days,
            "reason": reason,
        }
        for (
            document,
            line,
            status_code,
            status_name,
            requester_name,
            leave_type_name,
            start_date,
            end_date,
            days,
            reason,
        ) in rows
    ]
