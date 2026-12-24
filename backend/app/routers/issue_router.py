from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.issue import (
    IssueCommentCreate,
    IssueCommentResponse,
    IssueCreate,
    IssueDetailResponse,
    IssueHistoryResponse,
    IssueListResponse,
    IssueUpdate,
)
from app.services import issue_service


router = APIRouter(
    prefix="/api/issues",
    tags=["Issues"],
)


@router.post(
    "",
    response_model=IssueDetailResponse,
    status_code=201,
)
def create_issue(
    request: IssueCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        request.reporter_id is not None
        and request.reporter_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 이슈를 등록할 수 없습니다.",
        )

    return issue_service.create_issue(
        db=db,
        reporter_id=current_user.id,
        request=request,
    )


@router.get(
    "",
    response_model=list[IssueListResponse],
)
def get_issues(
    status: str | None = None,
    issue_type: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    reporter_id: int | None = None,
    application_id: int | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return issue_service.get_issues(
        db=db,
        status=status,
        issue_type=issue_type,
        priority=priority,
        assignee_id=assignee_id,
        reporter_id=reporter_id,
        application_id=application_id,
    )


@router.get(
    "/{issue_id}",
    response_model=IssueDetailResponse,
)
def get_issue(
    issue_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return issue_service.get_issue(
        db=db,
        issue_id=issue_id,
    )


@router.patch(
    "/{issue_id}",
    response_model=IssueDetailResponse,
)
def update_issue(
    issue_id: int,
    request: IssueUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        request.actor_id is not None
        and request.actor_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 이슈를 수정할 수 없습니다.",
        )

    return issue_service.update_issue(
        db=db,
        issue_id=issue_id,
        actor_id=current_user.id,
        request=request,
    )


@router.post(
    "/{issue_id}/comments",
    response_model=IssueCommentResponse,
    status_code=201,
)
def create_issue_comment(
    issue_id: int,
    request: IssueCommentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        request.author_id is not None
        and request.author_id != current_user.id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="타인 명의로 댓글을 작성할 수 없습니다.",
        )

    return issue_service.create_issue_comment(
        db=db,
        issue_id=issue_id,
        author_id=current_user.id,
        request=request,
    )


@router.get(
    "/{issue_id}/comments",
    response_model=list[IssueCommentResponse],
)
def get_issue_comments(
    issue_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return issue_service.get_issue_comments(
        db=db,
        issue_id=issue_id,
        viewer_id=current_user.id,
    )


@router.get(
    "/{issue_id}/histories",
    response_model=list[IssueHistoryResponse],
)
def get_issue_histories(
    issue_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return issue_service.get_issue_histories(
        db=db,
        issue_id=issue_id,
    )
