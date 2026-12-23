from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.code_group import CodeGroup
from app.models.common_code import CommonCode


def find_code_group_by_code(
    db: Session,
    group_code: str,
) -> CodeGroup | None:
    stmt = select(CodeGroup).where(
        CodeGroup.code == group_code,
        CodeGroup.is_active.is_(True),
    )

    return db.scalar(stmt)


def find_common_codes_by_group_id(
    db: Session,
    group_id: int,
) -> list[CommonCode]:
    stmt = (
        select(CommonCode)
        .where(
            CommonCode.group_id == group_id,
            CommonCode.is_active.is_(True),
        )
        .order_by(CommonCode.sort_order, CommonCode.id)
    )

    return list(db.scalars(stmt).all())
