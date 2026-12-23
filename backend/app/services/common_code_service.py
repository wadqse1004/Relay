from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.common_code import CommonCode
from app.repositories import common_code_repository


def get_common_codes(
    db: Session,
    group_code: str,
) -> list[CommonCode]:
    normalized_group_code = group_code.strip().upper()
    code_group = common_code_repository.find_code_group_by_code(
        db=db,
        group_code=normalized_group_code,
    )

    if code_group is None:
        raise HTTPException(
            status_code=404,
            detail=f"공통코드 그룹을 찾을 수 없습니다: {group_code}",
        )

    return common_code_repository.find_common_codes_by_group_id(
        db=db,
        group_id=code_group.id,
    )
