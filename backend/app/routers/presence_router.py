from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.presence import PresenceItem, PresenceSnapshotResponse
from app.services import presence_service


router = APIRouter(
    prefix="/api/presence",
    tags=["Presence"],
)


def _parse_user_ids(raw_user_ids: str | None) -> list[int] | None:
    if raw_user_ids is None:
        return None
    parts = [p.strip() for p in raw_user_ids.split(",") if p.strip()]
    if not parts:
        return []
    parsed: list[int] = []
    for part in parts:
        try:
            uid = int(part)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="user_ids 파라미터는 양의 정수 목록이어야 합니다.",
            )
        if uid <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="user_ids 파라미터는 양의 정수 목록이어야 합니다.",
            )
        parsed.append(uid)
    return parsed


@router.get("", response_model=PresenceSnapshotResponse)
def get_presence_list(
    user_ids: str | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    parsed_ids = _parse_user_ids(user_ids)
    return presence_service.get_presence_snapshot(db, user_ids=parsed_ids)


@router.get("/{user_id}", response_model=PresenceItem)
def get_user_presence(
    user_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return presence_service.get_user_presence(db, user_id=user_id)
