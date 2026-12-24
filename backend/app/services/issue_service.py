from datetime import datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.socketio_server import emit_notifications_after_commit
from app.models.issue import Issue
from app.models.issue_comment import IssueComment
from app.models.issue_history import IssueHistory
from app.repositories import issue_repository
from app.schemas.issue import IssueCommentCreate, IssueCreate, IssueUpdate
from app.services import mention_service, notification_service


ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "OPEN": {"IN_PROGRESS", "HOLD", "CLOSED"},
    "IN_PROGRESS": {"OPEN", "IN_REVIEW", "RESOLVED", "HOLD"},
    "IN_REVIEW": {"IN_PROGRESS", "RESOLVED", "HOLD"},
    "RESOLVED": {"CLOSED", "IN_PROGRESS", "OPEN"},
    "HOLD": {"OPEN", "IN_PROGRESS", "CLOSED"},
    "CLOSED": {"OPEN"},
}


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
    reporter_id: int,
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
            user_id=reporter_id,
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
            reporter_id=reporter_id,
            assignee_id=request.assignee_id,
            due_date=request.due_date,
            resolved_at=None,
            closed_at=None,
            is_active=True,
            created_by=reporter_id,
            created_at=now,
            updated_by=reporter_id,
            updated_at=now,
        )

        issue_repository.add_issue(db, issue)

        history = IssueHistory(
            issue_id=issue.id,
            actor_id=reporter_id,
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


def update_issue(
    db: Session,
    issue_id: int,
    actor_id: int,
    request: IssueUpdate,
) -> dict:
    try:
        roles = permissions.get_user_role_codes(db, actor_id)
        if not permissions.can_manage_issue(roles):
            raise HTTPException(
                status_code=403,
                detail="이슈 수정 권한이 없습니다.",
            )

        issue = issue_repository.find_active_issue_model_for_update(
            db=db,
            issue_id=issue_id,
        )

        if issue is None:
            raise HTTPException(
                status_code=404,
                detail="이슈를 찾을 수 없습니다.",
            )

        fields_set = request.model_fields_set
        now = datetime.now()
        histories_to_add: list[IssueHistory] = []
        has_changes = False

        # 1. 상태 변경 검증 및 처리
        if "status" in fields_set:
            if request.status is None:
                raise HTTPException(
                    status_code=400,
                    detail="이슈 상태 코드는 비워둘 수 없습니다.",
                )

            normalized_status = _normalize_code(request.status)
            new_status_code_obj = issue_repository.find_common_code(
                db=db,
                group_code="ISSUE_STATUS",
                code=normalized_status,
            )

            if new_status_code_obj is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"유효하지 않은 이슈 상태 코드입니다: {request.status}",
                )

            current_status_obj = issue_repository.find_common_code_by_id(
                db=db,
                code_id=issue.status_id,
            )
            current_status_code = (
                current_status_obj.code if current_status_obj is not None else ""
            )
            current_status_name = (
                current_status_obj.name if current_status_obj is not None else current_status_code
            )

            if new_status_code_obj.id != issue.status_id:
                allowed_targets = ALLOWED_STATUS_TRANSITIONS.get(
                    current_status_code,
                    set(),
                )
                if new_status_code_obj.code not in allowed_targets:
                    raise HTTPException(
                        status_code=400,
                        detail=f"허용되지 않는 상태 전이입니다: {current_status_code} → {new_status_code_obj.code}",
                    )

                if (
                    current_status_code == "CLOSED"
                    and new_status_code_obj.code == "OPEN"
                    and not permissions.can_reopen_closed_issue(roles)
                ):
                    raise HTTPException(
                        status_code=403,
                        detail="종료(CLOSED) 상태의 이슈는 관리자만 재오픈할 수 있습니다.",
                    )

                issue.status_id = new_status_code_obj.id

                if new_status_code_obj.code == "RESOLVED":
                    issue.resolved_at = now
                    issue.closed_at = None
                elif new_status_code_obj.code == "CLOSED":
                    issue.closed_at = now
                elif (
                    current_status_code in {"RESOLVED", "CLOSED"}
                    and new_status_code_obj.code in {"OPEN", "IN_PROGRESS"}
                ):
                    issue.resolved_at = None
                    issue.closed_at = None

                histories_to_add.append(
                    IssueHistory(
                        issue_id=issue.id,
                        actor_id=actor_id,
                        action_type="STATUS_CHANGE",
                        field_name="status",
                        old_value=current_status_code,
                        new_value=new_status_code_obj.code,
                        comment=f"상태 변경 ({current_status_name} → {new_status_code_obj.name})",
                        created_at=now,
                    )
                )
                has_changes = True

        # 2. 담당자 배정 및 배정 해제 검증 및 처리
        if "assignee_id" in fields_set:
            new_assignee_id = request.assignee_id
            new_assignee_label = "미배정"

            if new_assignee_id is not None:
                new_assignee = issue_repository.find_user_by_id(
                    db=db,
                    user_id=new_assignee_id,
                )
                if new_assignee is None:
                    raise HTTPException(
                        status_code=400,
                        detail="유효하지 않거나 비활성화된 담당자입니다.",
                    )
                new_assignee_label = new_assignee.name

            if new_assignee_id != issue.assignee_id:
                old_assignee_label = "미배정"
                if issue.assignee_id is not None:
                    old_assignee = issue_repository.find_user_any_by_id(
                        db=db,
                        user_id=issue.assignee_id,
                    )
                    old_assignee_label = (
                        old_assignee.name
                        if old_assignee is not None
                        else str(issue.assignee_id)
                    )

                issue.assignee_id = new_assignee_id
                histories_to_add.append(
                    IssueHistory(
                        issue_id=issue.id,
                        actor_id=actor_id,
                        action_type="ASSIGN",
                        field_name="assignee_id",
                        old_value=old_assignee_label,
                        new_value=new_assignee_label,
                        comment=f"담당자 변경 ({old_assignee_label} → {new_assignee_label})",
                        created_at=now,
                    )
                )
                has_changes = True

        # 3. 우선순위 변경 검증 및 처리
        if "priority" in fields_set:
            if request.priority is None:
                raise HTTPException(
                    status_code=400,
                    detail="우선순위 코드는 비워둘 수 없습니다.",
                )

            normalized_priority = _normalize_code(request.priority)
            new_priority_obj = issue_repository.find_common_code(
                db=db,
                group_code="ISSUE_PRIORITY",
                code=normalized_priority,
            )

            if new_priority_obj is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"유효하지 않은 우선순위 코드입니다: {request.priority}",
                )

            if new_priority_obj.id != issue.priority_id:
                current_priority_obj = issue_repository.find_common_code_by_id(
                    db=db,
                    code_id=issue.priority_id,
                )
                current_priority_code = (
                    current_priority_obj.code
                    if current_priority_obj is not None
                    else ""
                )
                current_priority_name = (
                    current_priority_obj.name
                    if current_priority_obj is not None
                    else current_priority_code
                )

                issue.priority_id = new_priority_obj.id
                histories_to_add.append(
                    IssueHistory(
                        issue_id=issue.id,
                        actor_id=actor_id,
                        action_type="PRIORITY_CHANGE",
                        field_name="priority",
                        old_value=current_priority_code,
                        new_value=new_priority_obj.code,
                        comment=f"우선순위 변경 ({current_priority_name} → {new_priority_obj.name})",
                        created_at=now,
                    )
                )
                has_changes = True

        if has_changes:
            issue.updated_by = actor_id
            issue.updated_at = now
            for history in histories_to_add:
                issue_repository.add_issue_history(db, history)
            db.commit()

        row = issue_repository.find_issue_by_id(db, issue.id)
        if row is None:
            raise HTTPException(
                status_code=500,
                detail="수정된 이슈를 조회할 수 없습니다.",
            )

        return _serialize_issue_detail_row(row)

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("UPDATE ISSUE ERROR:", repr(e))

        raise HTTPException(
            status_code=500,
            detail="이슈 수정 처리 중 오류가 발생했습니다.",
        )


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
    author_id: int,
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
            user_id=author_id,
        )

        if author is None:
            raise HTTPException(
                status_code=400,
                detail="유효하지 않은 작성자입니다.",
            )

        author_roles = permissions.get_user_role_codes(db, author_id)

        if request.is_internal and not permissions.can_access_internal_comments(
            author_roles
        ):
            raise HTTPException(
                status_code=403,
                detail="내부 메모 작성 권한이 없습니다.",
            )

        mentioned_user_ids = mention_service.resolve_mention_recipients(
            db=db,
            author_id=author_id,
            mentions=request.mentions,
            allow_all=permissions.can_use_all_mention(author_roles),
        )

        # 내부 메모의 멘션 알림은 내부 메모 열람 권한이 있는 사용자에게만 전달
        if request.is_internal and mentioned_user_ids:
            mentioned_user_ids = permissions.filter_internal_comment_recipients(
                db=db,
                user_ids=mentioned_user_ids,
            )

        now = datetime.now()

        comment = IssueComment(
            issue_id=issue.id,
            author_id=author_id,
            content=content,
            is_internal=request.is_internal,
            is_active=True,
            created_by=author_id,
            created_at=now,
            updated_by=author_id,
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
    viewer_id: int,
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

    viewer_roles = permissions.get_user_role_codes(db, viewer_id)
    include_internal = permissions.can_access_internal_comments(viewer_roles)

    rows = issue_repository.find_issue_comments_by_issue_id(
        db=db,
        issue_id=issue_id,
        include_internal=include_internal,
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
