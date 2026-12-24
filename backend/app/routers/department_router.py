from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.department import DepartmentResponse
from app.services import department_service


router = APIRouter(
    prefix="/api/departments",
    tags=["Departments"],
)


@router.get("", response_model=list[DepartmentResponse])
def get_departments(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return department_service.get_departments(db)
