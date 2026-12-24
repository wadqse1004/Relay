from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    verify_password,
)
from app.models.user import User
from app.repositories import user_repository
from app.schemas.auth import LoginRequest


def login(
    db: Session,
    request: LoginRequest,
) -> str:
    user = user_repository.find_by_email(
        db,
        request.email,
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not verify_password(
        request.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="비활성화된 사용자입니다.",
        )

    return create_access_token(
        subject=str(user.id)
    )


def get_current_user_profile(
    db: Session,
    user: User,
) -> dict:
    department_name = user_repository.find_department_name_by_id(
        db,
        user.department_id,
    )
    roles = user_repository.find_active_role_codes_by_user_id(
        db,
        user.id,
    )

    return {
        "id": user.id,
        "employee_no": user.employee_no,
        "name": user.name,
        "email": user.email,
        "department_id": user.department_id,
        "department_name": department_name,
        "roles": roles,
    }
