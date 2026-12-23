from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.socketio_server import emit_notifications_after_commit
from app.models.issue import Issue
from app.models.issue_comment import IssueComment
from app.models.issue_history import IssueHistory
from app.repositories import issue_repository
from app.schemas.issue import IssueCommentCreate, IssueCreate
from app.services import mention_service, notification_service


def _normalize_code(value: str) -> str:
    return value.strip().upper()


def _serialize_issue_list_row(row) -> dict:
    (
        issue,
        application_code,
        application_name,
        issue_type_code,
        issue_type_name,
        status_code,
        status_name,
        priority_code,
        priority_name,
        reporter_name,
        assignee_name,
    ) = row

    return {
        "id": issue.id,
        "issue_no": issue.issue_no,
        "application_id": issue.application_id,
        "application_code": application_code,
        "application_name": application_name,
        "issue_type_id": issue.issue_type_id,
        "issue_type_code": issue_type_code,
        "issue_type_name": issue_type_name,
        "status_id": issue.status_id,
        "status_code": status_code,
        "status_name": status_name,
        "priority_id": issue.priority_id,
        "priority_code": priority_code,
        "priority_name": priority_name,
        "title": issue.title,
        "reporter_id": issue.reporter_id,
        "reporter_name": reporter_name,
        "assignee_id": issue.assignee_id,
        "assignee_name": assignee_name,
        "due_date": issue.due_date,
        "resolved_at": issue.resolved_at,
        "closed_at": issue.closed_at,
        "is_active": issue.is_active,
        "created_at": issue.created_at,
        "updated_at": issue.updated_at,
    }


def _serialize_issue_detail_row(row) -> dict:
    issue = row[0]
    data = _serialize_issue_list_row(row)
    data["description"] = issue.description
    data["created_by"] = issue.created_by
    data["updated_by"] = issue.updated_by

    return data


def _resolve_common_code_id(
    db: Session,
    group_code: str,
    code: str,
    error_label: str,
) -> tuple[int, str]:
    normalized_code = _normalize_code(code)
    common_code = issue_repository.find_common_code(
        db=db,
        group_code=group_code,
        code=normalized_code,
    )

    if common_code is None:
        raise HTTPException(
            status_code=400,
            detail=f"유효하지 않은 {error_label} 코드입니다: {code}",
        )

    return common_code.id, common_code.code


def create_issue(
    db: Session,
    request: IssueCreate,
) -> dict:
    try:
        application = issue_repository.find_application_by_id(
            db=db,
            application_id=request.application_id,
        )

        if application is None:
            raise HTTPException(
                status_code=400,
                detail="유효하지 않은 애플리케이션입니다.",
            )

        issue_type_id, _ = _resolve_common_code_id(
            db=db,
            group_code="ISSUE_TYPE",
            code=request.issue_type,
            error_label="이슈 유형",
        )

        priority_id, _ = _resolve_common_code_id(
            db=db,
            group_code="ISSUE_PRIORITY",
            code=request.priority,
            error_label="우선순위",
        )

        open_status = issue_repository.find_common_code(
            db=db,
            group_code="ISSUE_STATUS",
            code="OPEN",
        )

        if open_status is None:
            raise HTTPException(
                status_code=500,
                detail="기본 이슈 상태 코드(OPEN)를 찾을 수 없습니다.",
            )

        reporter = issue_repository.find_user_by_id(
            db=db,
            user_id=request.reporter_id,
        )

        if reporter is None:
            raise HTTPException(
                status_code=400,
                detail="유효하지 않은 등록자입니다.",
            )

        if request.assignee_id is not None:
            assignee = issue_repository.find_user_by_id(
                db=db,
                user_id=request.assignee_id,
            )

            if assignee is None:
                raise HTTPException(
                    status_code=400,
                    detail="유효하지 않은 담당자입니다.",
                )

        now = datetime.now()
        issue_no = f"ISS-{now:%Y%m%d}-{uuid4().hex[:8].upper()}"

        issue = Issue(
            issue_no=issue_no,
            application_id=request.application_id,
            issue_type_id=issue_type_id,
            status_id=open_status.id,
            priority_id=priority_id,
            title=request.title.strip(),
            description=request.description.strip(),
            reporter_id=request.reporter_id,
            assignee_id=request.assignee_id,
            due_date=request.due_date,
            resolved_at=None,
            closed_at=None,
            is_active=True,
            created_by=request.reporter_id,
            created_at=now,
            updated_by=request.reporter_id,
            updated_at=now,
        )

        issue_repository.add_issue(db, issue)

        history = IssueHistory(
            issue_id=issue.id,
            actor_id=request.reporter_id,
            action_type="CREATE",
            field_name=None,
            old_value=None,
            new_value=open_status.code,
            comment="이슈 등록",
            created_at=now,
        )

        issue_repository.add_issue_history(db, history)

        db.commit()

        row = issue_repository.find_issue_by_id(db, issue.id)

        if row is None:
            raise HTTPException(
                status_code=500,
                detail="생성된 이슈를 조회할 수 없습니다.",
            )

        return _serialize_issue_detail_row(row)

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("CREATE ISSUE ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="이슈 생성 처리 중 오류가 발생했습니다.",
        )


def get_issues(
    db: Session,
    status: str | None = None,
    issue_type: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    reporter_id: int | None = None,
    application_id: int | None = None,
) -> list[dict]:
    status_id = None
    issue_type_id = None
    priority_id = None

    if status is not None:
        status_id, _ = _resolve_common_code_id(
            db=db,
            group_code="ISSUE_STATUS",
            code=status,
            error_label="이슈 상태",
        )

    if issue_type is not None:
        issue_type_id, _ = _resolve_common_code_id(
            db=db,
            group_code="ISSUE_TYPE",
            code=issue_type,
            error_label="이슈 유형",
        )

    if priority is not None:
        priority_id, _ = _resolve_common_code_id(
            db=db,
            group_code="ISSUE_PRIORITY",
            code=priority,
            error_label="우선순위",
        )

    rows = issue_repository.find_issues(
        db=db,
        status_id=status_id,
        issue_type_id=issue_type_id,
        priority_id=priority_id,
        assignee_id=assignee_id,
        reporter_id=reporter_id,
        application_id=application_id,
    )

    return [_serialize_issue_list_row(row) for row in rows]


def get_issue(
    db: Session,
    issue_id: int,
) -> dict:
    row = issue_repository.find_issue_by_id(db, issue_id)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="이슈를 찾을 수 없습니다.",
        )

    return _serialize_issue_detail_row(row)


def _serialize_issue_comment_row(
    row,
    mentioned_user_ids: list[int] | None = None,
) -> dict:
    comment, author_name = row

    return {
        "id": comment.id,
        "issue_id": comment.issue_id,
        "author_id": comment.author_id,
        "author_name": author_name,
        "content": comment.content,
        "is_internal": comment.is_internal,
        "is_active": comment.is_active,
        "mentioned_user_ids": mentioned_user_ids or [],
        "created_at": comment.created_at,
        "updated_at": comment.updated_at,
    }


def _serialize_issue_history_row(row) -> dict:
    history, actor_name = row

    return {
        "id": history.id,
        "issue_id": history.issue_id,
        "actor_id": history.actor_id,
        "actor_name": actor_name,
        "action": history.action_type,
        "field_name": history.field_name,
        "before_value": history.old_value,
        "after_value": history.new_value,
        "comment": history.comment,
        "created_at": history.created_at,
    }


def create_issue_comment(
    db: Session,
    issue_id: int,
    request: IssueCommentCreate,
) -> dict:
    try:
        issue = issue_repository.find_active_issue_model_by_id(
            db=db,
            issue_id=issue_id,
        )

        if issue is None:
            raise HTTPException(
                status_code=404,
                detail="이슈를 찾을 수 없습니다.",
            )

        content = request.content.strip()

        if not content:
            raise HTTPException(
                status_code=400,
                detail="댓글 내용을 입력해주세요.",
            )

        author = issue_repository.find_user_by_id(
            db=db,
            user_id=request.author_id,
        )

        if author is None:
            raise HTTPException(
                status_code=400,
                detail="유효하지 않은 작성자입니다.",
            )

        mentioned_user_ids = mention_service.resolve_mention_recipients(
            db=db,
            author_id=request.author_id,
            mentions=request.mentions,
        )

        now = datetime.now()

        comment = IssueComment(
            issue_id=issue.id,
            author_id=request.author_id,
            content=content,
            is_internal=request.is_internal,
            is_active=True,
            created_by=request.author_id,
            created_at=now,
            updated_by=request.author_id,
            updated_at=now,
        )

        issue_repository.add_issue_comment(db, comment)

        created_notifications = []
        if mentioned_user_ids:
            created_notifications = (
                notification_service.create_issue_mention_notifications(
                    db=db,
                    issue=issue,
                    author=author,
                    recipient_ids=mentioned_user_ids,
                    created_at=now,
                )
            )

        db.commit()

        notification_payloads = [
            notification_service.build_notification_event_payload(
                notification=notification,
                notification_type=type_code,
                notification_type_name=type_name,
            )
            for notification, type_code, type_name in created_notifications
        ]

        row = issue_repository.find_issue_comment_by_id(db, comment.id)

        if row is None:
            raise HTTPException(
                status_code=500,
                detail="생성된 댓글을 조회할 수 없습니다.",
            )

        response_data = _serialize_issue_comment_row(
            row,
            mentioned_user_ids=mentioned_user_ids,
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("CREATE ISSUE COMMENT ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="댓글 등록 처리 중 오류가 발생했습니다.",
        )

    # DB Transaction commit 완료 이후 best-effort 실시간 전송 (실패해도 rollback 금지)
    if notification_payloads:
        emit_notifications_after_commit(notification_payloads)

    return response_data


def get_issue_comments(
    db: Session,
    issue_id: int,
) -> list[dict]:
    issue = issue_repository.find_active_issue_model_by_id(
        db=db,
        issue_id=issue_id,
    )

    if issue is None:
        raise HTTPException(
            status_code=404,
            detail="이슈를 찾을 수 없습니다.",
        )

    rows = issue_repository.find_issue_comments_by_issue_id(
        db=db,
        issue_id=issue_id,
    )

    return [_serialize_issue_comment_row(row) for row in rows]


def get_issue_histories(
    db: Session,
    issue_id: int,
) -> list[dict]:
    issue = issue_repository.find_active_issue_model_by_id(
        db=db,
        issue_id=issue_id,
    )

    if issue is None:
        raise HTTPException(
            status_code=404,
            detail="이슈를 찾을 수 없습니다.",
        )

    rows = issue_repository.find_issue_history_rows_by_issue_id(
        db=db,
        issue_id=issue_id,
    )

    return [_serialize_issue_history_row(row) for row in rows]
