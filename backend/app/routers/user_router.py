from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.user import UserDirectoryItem, UserResponse
from app.services import user_service


router = APIRouter(
    prefix="/api/users",
    tags=["Users"],
)


@router.get("", response_model=list[UserResponse])
def get_users(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return user_service.get_users(db)


@router.get("/directory", response_model=list[UserDirectoryItem])
def get_user_directory(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return user_service.get_user_directory(db)


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return user_service.get_user(db, user_id)
