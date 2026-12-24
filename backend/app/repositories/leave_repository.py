from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.leave_balance import LeaveBalance
from app.models.leave_request import LeaveRequest
from app.models.approval_document import ApprovalDocument
from app.models.common_code import CommonCode

def find_leave_balance(
    db: Session,
    user_id: int,
    year: int,
) -> LeaveBalance | None:
    stmt = select(LeaveBalance).where(
        LeaveBalance.user_id == user_id,
        LeaveBalance.year == year,
    )

    return db.scalar(stmt)


def find_leave_balance_for_update(
    db: Session,
    user_id: int,
    year: int,
) -> LeaveBalance | None:
    stmt = (
        select(LeaveBalance)
        .where(
            LeaveBalance.user_id == user_id,
            LeaveBalance.year == year,
        )
        .with_for_update()
    )

    return db.scalar(stmt)


def deduct_leave_balance_atomically(
    db: Session,
    balance_id: int,
    days: Decimal,
    updated_by: int,
    updated_at: datetime,
) -> int:
    stmt = (
        update(LeaveBalance)
        .where(
            LeaveBalance.id == balance_id,
            LeaveBalance.remaining_days >= days,
        )
        .values(
            used_days=LeaveBalance.used_days + days,
            remaining_days=LeaveBalance.remaining_days - days,
            updated_by=updated_by,
            updated_at=updated_at,
        )
    )

    result = db.execute(stmt)
    db.flush()
    return int(result.rowcount or 0)


def add_leave_request(
    db: Session,
    leave_request: LeaveRequest,
) -> LeaveRequest:
    db.add(leave_request)
    db.flush()

    return leave_request

def find_leave_request_by_document_id(
    db: Session,
    document_id: int,
) -> LeaveRequest | None:
    stmt = select(LeaveRequest).where(
        LeaveRequest.approval_document_id == document_id,
        LeaveRequest.is_active.is_(True),
    )

    return db.scalar(stmt)

def find_leave_requests_by_user(
    db: Session,
    user_id: int,
):
    stmt = (
        select(
            LeaveRequest,
            CommonCode.code.label("status_code"),
            CommonCode.name.label("status_name"),
        )
        .join(
            ApprovalDocument,
            ApprovalDocument.id
            == LeaveRequest.approval_document_id,
        )
        .join(
            CommonCode,
            CommonCode.id
            == ApprovalDocument.status_id,
        )
        .where(
            LeaveRequest.user_id == user_id,
            LeaveRequest.is_active.is_(True),
        )
        .order_by(
            LeaveRequest.created_at.desc()
        )
    )

    return db.execute(stmt).all()