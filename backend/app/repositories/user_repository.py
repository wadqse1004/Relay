from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.department import Department
from app.models.role import Role, UserRole
from app.models.user import User


def find_all(db: Session) -> list[User]:
    statement = select(User).order_by(User.id)

    return list(db.scalars(statement).all())


def find_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def find_active_user_ids(
    db: Session,
    user_ids: set[int] | list[int],
) -> set[int]:
    if not user_ids:
        return set()
    statement = select(User.id).where(
        User.id.in_(user_ids),
        User.is_active.is_(True),
    )
    return {int(uid) for uid in db.scalars(statement).all()}


def find_by_email(
    db: Session,
    email: str,
) -> User | None:
    statement = (
        select(User)
        .where(User.email == email)
    )

    return db.scalar(statement)


def find_department_name_by_id(
    db: Session,
    department_id: int | None,
) -> str | None:
    if department_id is None:
        return None

    statement = select(Department.name).where(
        Department.id == department_id
    )
    return db.scalar(statement)


def find_active_role_codes_by_user_id(
    db: Session,
    user_id: int,
) -> list[str]:
    statement = (
        select(Role.code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_id == user_id,
            UserRole.is_active.is_(True),
            Role.is_active.is_(True),
        )
        .order_by(Role.id.asc())
    )

    return list(db.scalars(statement).all())
