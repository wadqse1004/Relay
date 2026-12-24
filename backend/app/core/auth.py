from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import TokenValidationError, decode_access_token
from app.models.user import User
from app.repositories import user_repository


bearer_scheme = HTTPBearer(auto_error=False)


class AuthError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def authenticate_access_token(
    db: Session,
    token: str,
) -> tuple[User, float]:
    """
    REST와 Socket.IO가 공통으로 사용하는 Access Token 검증 및 활성 사용자 조회 함수.
    """
    try:
        user_id, exp_timestamp = decode_access_token(token)
    except TokenValidationError as exc:
        raise AuthError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=exc.message,
        ) from exc

    user = user_repository.find_by_id(db, user_id)
    if user is None:
        raise AuthError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증된 사용자를 찾을 수 없습니다.",
        )

    if not user.is_active:
        raise AuthError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="비활성화된 사용자입니다.",
        )

    return user, exp_timestamp


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="인증 토큰이 필요합니다.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user, _ = authenticate_access_token(db, credentials.credentials)
    except AuthError as exc:
        headers = (
            {"WWW-Authenticate": "Bearer"}
            if exc.status_code == status.HTTP_401_UNAUTHORIZED
            else None
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers=headers,
        ) from exc

    return user
