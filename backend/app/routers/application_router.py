from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.application import ApplicationResponse
from app.services import application_service


router = APIRouter(
    prefix="/api/applications",
    tags=["Applications"],
)


@router.get("", response_model=list[ApplicationResponse])
def get_applications(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return application_service.get_applications(db)
