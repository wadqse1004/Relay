from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.models.channel_member import ChannelMember
from app.models.department import Department
from app.models.user import User


def search_active_users(
    db: Session,
    query: str,
    exclude_user_id: int | None = None,
    limit: int = 10,
):
    stmt = (
        select(
            User.id,
            User.name,
            Department.name.label("department_name"),
        )
        .outerjoin(
            Department,
            Department.id == User.department_id,
        )
        .where(User.is_active.is_(True))
    )

    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)

    if query:
        pattern = f"%{query}%"
        stmt = stmt.where(
            or_(
                User.name.ilike(pattern),
                Department.name.ilike(pattern),
            )
        )

    stmt = stmt.order_by(User.name.asc(), User.id.asc()).limit(limit)

    return db.execute(stmt).all()


def search_active_departments(
    db: Session,
    query: str,
    limit: int = 10,
) -> list[Department]:
    stmt = select(Department).where(Department.is_active.is_(True))

    if query:
        stmt = stmt.where(Department.name.ilike(f"%{query}%"))

    stmt = stmt.order_by(Department.sort_order.asc(), Department.id.asc()).limit(limit)

    return list(db.scalars(stmt).all())


def find_user_by_id(
    db: Session,
    user_id: int,
) -> User | None:
    return db.get(User, user_id)


def find_department_by_id(
    db: Session,
    department_id: int,
) -> Department | None:
    return db.get(Department, department_id)


def find_active_user_ids_by_department_id(
    db: Session,
    department_id: int,
) -> list[int]:
    stmt = select(User.id).where(
        User.department_id == department_id,
        User.is_active.is_(True),
    )

    return list(db.scalars(stmt).all())


def find_all_active_user_ids(db: Session) -> list[int]:
    stmt = select(User.id).where(User.is_active.is_(True))

    return list(db.scalars(stmt).all())


def search_active_channel_member_users(
    db: Session,
    channel_id: int,
    query: str,
    exclude_user_id: int | None = None,
    limit: int = 10,
):
    stmt = (
        select(
            User.id,
            User.name,
            Department.name.label("department_name"),
        )
        .join(
            ChannelMember,
            (ChannelMember.user_id == User.id)
            & (ChannelMember.channel_id == channel_id)
            & (ChannelMember.is_active.is_(True)),
        )
        .outerjoin(
            Department,
            Department.id == User.department_id,
        )
        .where(User.is_active.is_(True))
    )

    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)

    if query:
        pattern = f"%{query}%"
        stmt = stmt.where(
            or_(
                User.name.ilike(pattern),
                Department.name.ilike(pattern),
            )
        )

    stmt = stmt.order_by(User.name.asc(), User.id.asc()).limit(limit)
    return db.execute(stmt).all()


def search_active_departments_in_channel(
    db: Session,
    channel_id: int,
    query: str,
    limit: int = 10,
) -> list[Department]:
    member_exists = exists(
        select(ChannelMember.id)
        .join(User, User.id == ChannelMember.user_id)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.is_active.is_(True),
            User.is_active.is_(True),
            User.department_id == Department.id,
        )
    )
    stmt = select(Department).where(
        Department.is_active.is_(True),
        member_exists,
    )

    if query:
        stmt = stmt.where(Department.name.ilike(f"%{query}%"))

    stmt = stmt.order_by(Department.sort_order.asc(), Department.id.asc()).limit(limit)
    return list(db.scalars(stmt).all())
