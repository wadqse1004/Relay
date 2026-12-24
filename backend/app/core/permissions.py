from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.role import Role, UserRole
from app.repositories import user_repository


ADMIN_ROLES = frozenset({"MANAGER", "SYSTEM_ADMIN"})
ISSUE_MANAGER_ROLES = frozenset({"DEVELOPER", "MANAGER", "SYSTEM_ADMIN"})
INTERNAL_COMMENT_ROLES = frozenset({"DEVELOPER", "MANAGER", "SYSTEM_ADMIN"})
ALL_MENTION_ROLES = frozenset({"MANAGER", "SYSTEM_ADMIN"})


def get_user_role_codes(db: Session, user_id: int) -> set[str]:
    return set(user_repository.find_active_role_codes_by_user_id(db, user_id))


def can_manage_issue(roles: set[str]) -> bool:
    return bool(roles & ISSUE_MANAGER_ROLES)


def can_reopen_closed_issue(roles: set[str]) -> bool:
    return bool(roles & ADMIN_ROLES)


def can_access_internal_comments(roles: set[str]) -> bool:
    return bool(roles & INTERNAL_COMMENT_ROLES)


def can_use_all_mention(roles: set[str]) -> bool:
    return bool(roles & ALL_MENTION_ROLES)


def filter_internal_comment_recipients(
    db: Session,
    user_ids: list[int],
) -> list[int]:
    """
    내부 메모 멘션 시 내부 메모 열람 권한(DEVELOPER/MANAGER/SYSTEM_ADMIN)을
    가진 활성 사용자만 알림 수신자로 남긴다.
    """
    if not user_ids:
        return []

    stmt = (
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.user_id.in_(user_ids),
            UserRole.is_active.is_(True),
            Role.is_active.is_(True),
            Role.code.in_(INTERNAL_COMMENT_ROLES),
        )
        .distinct()
    )

    allowed_ids = set(db.scalars(stmt).all())
    return sorted(uid for uid in user_ids if uid in allowed_ids)
