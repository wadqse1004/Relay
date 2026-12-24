from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.approval import (
    ApprovalActionRequest,
    ApprovalDocumentCreate,
    ApprovalDocumentResponse,
    ApprovalInboxItemResponse,
)
from app.services import approval_service
from app.services.approval_service import (
    approve_document,
    get_approval_inbox,
    reject_document,
)


router = APIRouter(
    prefix="/api/approvals",
    tags=["Approvals"],
)


@router.post(
    "",
    response_model=ApprovalDocumentResponse,
    status_code=201,
)
def create_approval(
    request: ApprovalDocumentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        request.requester_id is not None
        and request.requester_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 결재문서를 상신할 수 없습니다.",
        )

    return approval_service.create_approval_document(
        db=db,
        requester_id=current_user.id,
        request=request,
    )


@router.post(
    "/{document_id}/approve",
    response_model=ApprovalDocumentResponse,
)
def approve(
    document_id: int,
    request: ApprovalActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        request.approver_id is not None
        and request.approver_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인의 결재 권한을 사용할 수 없습니다.",
        )

    return approve_document(
        db=db,
        document_id=document_id,
        approver_id=current_user.id,
        request=request,
    )


@router.post(
    "/{document_id}/reject",
    response_model=ApprovalDocumentResponse,
)
def reject(
    document_id: int,
    request: ApprovalActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        request.approver_id is not None
        and request.approver_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인의 결재 권한을 사용할 수 없습니다.",
        )

    return reject_document(
        db=db,
        document_id=document_id,
        approver_id=current_user.id,
        request=request,
    )


@router.get(
    "/inbox",
    response_model=list[ApprovalInboxItemResponse],
)
def get_inbox(
    approver_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if approver_id is not None and approver_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="본인의 결재함만 조회할 수 있습니다.",
        )

    return get_approval_inbox(
        db=db,
        approver_id=current_user.id,
    )
