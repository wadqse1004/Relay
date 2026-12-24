from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core import permissions
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.mention import MentionTargetItem
from app.services import mention_service


router = APIRouter(
    prefix="/api/mentions",
    tags=["Mentions"],
)


@router.get("/targets", response_model=list[MentionTargetItem])
def get_mention_targets(
    q: str = "",
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    roles = permissions.get_user_role_codes(db, current_user.id)

    return mention_service.search_mention_targets(
        db=db,
        q=q,
        current_user_id=current_user.id,
        limit=limit,
        allow_all=permissions.can_use_all_mention(roles),
    )
