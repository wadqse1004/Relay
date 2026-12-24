from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.leave import (
    LeaveBalanceResponse,
    LeaveRequestCreate,
    LeaveRequestListResponse,
    LeaveRequestResponse,
)
from app.services.leave_service import (
    create_leave_request,
    get_leave_balance,
    get_leave_requests,
)

router = APIRouter(
    prefix="/api/leaves",
    tags=["Leaves"],
)


@router.post(
    "",
    response_model=LeaveRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_leave(
    request: LeaveRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if request.user_id is not None and request.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 휴가를 신청할 수 없습니다.",
        )

    return create_leave_request(
        db=db,
        user_id=current_user.id,
        request=request,
    )


@router.get(
    "/balance",
    response_model=LeaveBalanceResponse,
)
def get_balance(
    year: int,
    user_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user_id is not None and user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="본인의 연차 잔액만 조회할 수 있습니다.",
        )

    return get_leave_balance(
        db=db,
        user_id=current_user.id,
        year=year,
    )


@router.get(
    "",
    response_model=list[LeaveRequestListResponse],
)
def get_leaves(
    user_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user_id is not None and user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="본인의 휴가 신청 내역만 조회할 수 있습니다.",
        )

    return get_leave_requests(
        db=db,
        user_id=current_user.id,
    )
