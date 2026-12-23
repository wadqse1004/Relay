from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.mention import MentionTargetItem
from app.services import mention_service


router = APIRouter(
    prefix="/api/mentions",
    tags=["Mentions"],
)


@router.get("/targets", response_model=list[MentionTargetItem])
def get_mention_targets(
    q: str = "",
    # TODO: JWT CurrentUser 연동 전 임시 query parameter
    current_user_id: int | None = None,
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    return mention_service.search_mention_targets(
        db=db,
        q=q,
        current_user_id=current_user_id,
        limit=limit,
    )
