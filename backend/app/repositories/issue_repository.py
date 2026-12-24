from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.models.application import Application
from app.models.code_group import CodeGroup
from app.models.common_code import CommonCode
from app.models.issue import Issue
from app.models.issue_comment import IssueComment
from app.models.issue_history import IssueHistory
from app.models.user import User


def find_common_code(
    db: Session,
    group_code: str,
    code: str,
) -> CommonCode | None:
    stmt = (
        select(CommonCode)
        .join(CodeGroup, CodeGroup.id == CommonCode.group_id)
        .where(
            CodeGroup.code == group_code,
            CodeGroup.is_active.is_(True),
            CommonCode.code == code,
            CommonCode.is_active.is_(True),
        )
    )

    return db.scalar(stmt)


def find_application_by_id(
    db: Session,
    application_id: int,
) -> Application | None:
    stmt = select(Application).where(
        Application.id == application_id,
        Application.is_active.is_(True),
    )

    return db.scalar(stmt)


def find_user_by_id(
    db: Session,
    user_id: int,
) -> User | None:
    stmt = select(User).where(
        User.id == user_id,
        User.is_active.is_(True),
    )

    return db.scalar(stmt)


def add_issue(
    db: Session,
    issue: Issue,
) -> Issue:
    db.add(issue)
    db.flush()

    return issue


def add_issue_history(
    db: Session,
    history: IssueHistory,
) -> IssueHistory:
    db.add(history)
    db.flush()

    return history


def _build_issue_base_query():
    issue_type_code = aliased(CommonCode)
    status_code = aliased(CommonCode)
    priority_code = aliased(CommonCode)
    reporter_user = aliased(User)
    assignee_user = aliased(User)

    stmt = (
        select(
            Issue,
            Application.code.label("application_code"),
            Application.name.label("application_name"),
            issue_type_code.code.label("issue_type_code"),
            issue_type_code.name.label("issue_type_name"),
            status_code.code.label("status_code"),
            status_code.name.label("status_name"),
            priority_code.code.label("priority_code"),
            priority_code.name.label("priority_name"),
            reporter_user.name.label("reporter_name"),
            assignee_user.name.label("assignee_name"),
        )
        .join(
            Application,
            Application.id == Issue.application_id,
        )
        .join(
            issue_type_code,
            issue_type_code.id == Issue.issue_type_id,
        )
        .join(
            status_code,
            status_code.id == Issue.status_id,
        )
        .join(
            priority_code,
            priority_code.id == Issue.priority_id,
        )
        .join(
            reporter_user,
            reporter_user.id == Issue.reporter_id,
        )
        .outerjoin(
            assignee_user,
            assignee_user.id == Issue.assignee_id,
        )
        .where(Issue.is_active.is_(True))
    )

    return stmt


def find_issue_by_id(
    db: Session,
    issue_id: int,
):
    stmt = _build_issue_base_query().where(Issue.id == issue_id)

    return db.execute(stmt).first()


def find_issues(
    db: Session,
    status_id: int | None = None,
    issue_type_id: int | None = None,
    priority_id: int | None = None,
    assignee_id: int | None = None,
    reporter_id: int | None = None,
    application_id: int | None = None,
):
    stmt = _build_issue_base_query()

    if status_id is not None:
        stmt = stmt.where(Issue.status_id == status_id)

    if issue_type_id is not None:
        stmt = stmt.where(Issue.issue_type_id == issue_type_id)

    if priority_id is not None:
        stmt = stmt.where(Issue.priority_id == priority_id)

    if assignee_id is not None:
        stmt = stmt.where(Issue.assignee_id == assignee_id)

    if reporter_id is not None:
        stmt = stmt.where(Issue.reporter_id == reporter_id)

    if application_id is not None:
        stmt = stmt.where(Issue.application_id == application_id)

    stmt = stmt.order_by(Issue.created_at.desc(), Issue.id.desc())

    return db.execute(stmt).all()


def find_issue_histories_by_issue_id(
    db: Session,
    issue_id: int,
) -> list[IssueHistory]:
    stmt = (
        select(IssueHistory)
        .where(IssueHistory.issue_id == issue_id)
        .order_by(IssueHistory.created_at.asc(), IssueHistory.id.asc())
    )

    return list(db.scalars(stmt).all())


def find_common_code_by_id(
    db: Session,
    code_id: int,
) -> CommonCode | None:
    return db.get(CommonCode, code_id)


def find_user_any_by_id(
    db: Session,
    user_id: int,
) -> User | None:
    return db.get(User, user_id)


def find_active_issue_model_by_id(
    db: Session,
    issue_id: int,
) -> Issue | None:
    stmt = select(Issue).where(
        Issue.id == issue_id,
        Issue.is_active.is_(True),
    )

    return db.scalar(stmt)


def find_active_issue_model_for_update(
    db: Session,
    issue_id: int,
) -> Issue | None:
    stmt = (
        select(Issue)
        .where(
            Issue.id == issue_id,
            Issue.is_active.is_(True),
        )
        .with_for_update()
    )

    return db.scalar(stmt)


def add_issue_comment(
    db: Session,
    comment: IssueComment,
) -> IssueComment:
    db.add(comment)
    db.flush()

    return comment


def find_issue_comment_by_id(
    db: Session,
    comment_id: int,
):
    stmt = (
        select(
            IssueComment,
            User.name.label("author_name"),
        )
        .join(
            User,
            User.id == IssueComment.author_id,
        )
        .where(
            IssueComment.id == comment_id,
            IssueComment.is_active.is_(True),
        )
    )

    return db.execute(stmt).first()


def find_issue_comments_by_issue_id(
    db: Session,
    issue_id: int,
    include_internal: bool = True,
):
    stmt = (
        select(
            IssueComment,
            User.name.label("author_name"),
        )
        .join(
            User,
            User.id == IssueComment.author_id,
        )
        .where(
            IssueComment.issue_id == issue_id,
            IssueComment.is_active.is_(True),
        )
    )

    if not include_internal:
        stmt = stmt.where(IssueComment.is_internal.is_(False))

    stmt = stmt.order_by(IssueComment.created_at.asc(), IssueComment.id.asc())

    return db.execute(stmt).all()


def find_issue_history_rows_by_issue_id(
    db: Session,
    issue_id: int,
):
    stmt = (
        select(
            IssueHistory,
            User.name.label("actor_name"),
        )
        .outerjoin(
            User,
            User.id == IssueHistory.actor_id,
        )
        .where(IssueHistory.issue_id == issue_id)
        .order_by(IssueHistory.created_at.asc(), IssueHistory.id.asc())
    )

    return db.execute(stmt).all()
