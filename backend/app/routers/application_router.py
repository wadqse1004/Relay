from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.application import ApplicationResponse
from app.services import application_service


router = APIRouter(
    prefix="/api/applications",
    tags=["Applications"],
)


@router.get("", response_model=list[ApplicationResponse])
def get_applications(
    db: Session = Depends(get_db),
):
    return application_service.get_applications(db)
