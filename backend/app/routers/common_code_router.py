from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.common_code import CommonCodeResponse
from app.services import common_code_service


router = APIRouter(
    prefix="/api/common-codes",
    tags=["CommonCodes"],
)


@router.get("/{group_code}", response_model=list[CommonCodeResponse])
def get_common_codes(
    group_code: str,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return common_code_service.get_common_codes(
        db=db,
        group_code=group_code,
    )
