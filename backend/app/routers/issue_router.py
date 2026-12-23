from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.issue import (
    IssueCommentCreate,
    IssueCommentResponse,
    IssueCreate,
    IssueDetailResponse,
    IssueHistoryResponse,
    IssueListResponse,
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
    db: Session = Depends(get_db),
):
    return issue_service.create_issue(
        db=db,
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
    db: Session = Depends(get_db),
):
    return issue_service.get_issue(
        db=db,
        issue_id=issue_id,
    )


@router.post(
    "/{issue_id}/comments",
    response_model=IssueCommentResponse,
    status_code=201,
)
def create_issue_comment(
    issue_id: int,
    request: IssueCommentCreate,
    db: Session = Depends(get_db),
):
    return issue_service.create_issue_comment(
        db=db,
        issue_id=issue_id,
        request=request,
    )


@router.get(
    "/{issue_id}/comments",
    response_model=list[IssueCommentResponse],
)
def get_issue_comments(
    issue_id: int,
    db: Session = Depends(get_db),
):
    return issue_service.get_issue_comments(
        db=db,
        issue_id=issue_id,
    )


@router.get(
    "/{issue_id}/histories",
    response_model=list[IssueHistoryResponse],
)
def get_issue_histories(
    issue_id: int,
    db: Session = Depends(get_db),
):
    return issue_service.get_issue_histories(
        db=db,
        issue_id=issue_id,
    )
