from datetime import datetime, timedelta, timezone

from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings


ACCESS_TOKEN_TYPE = "access"

password_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)


class TokenValidationError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def hash_password(password: str) -> str:
    return password_context.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str,
) -> bool:
    return password_context.verify(
        plain_password,
        hashed_password,
    )


def create_access_token(
    subject: str,
    expires_delta: timedelta | None = None,
) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta
        or timedelta(
            minutes=settings.access_token_expire_minutes
        )
    )

    payload = {
        "sub": subject,
        "type": ACCESS_TOKEN_TYPE,
        "exp": expire,
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> tuple[int, float]:
    """
    JWT Access Token 서명, 만료 시간, 토큰 유형, subject를 검증하고
    (user_id, exp_timestamp)를 반환한다.
    """
    if not token or not token.strip():
        raise TokenValidationError("인증 토큰이 필요합니다.")

    try:
        payload = jwt.decode(
            token.strip(),
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require_exp": True, "require_sub": True},
        )
    except ExpiredSignatureError as exc:
        raise TokenValidationError("인증 토큰이 만료되었습니다.") from exc
    except JWTError as exc:
        raise TokenValidationError("유효하지 않은 인증 토큰입니다.") from exc

    token_type = payload.get("type")
    if token_type != ACCESS_TOKEN_TYPE:
        raise TokenValidationError("유효하지 않은 토큰 유형입니다.")

    raw_subject = payload.get("sub")
    if (
        not isinstance(raw_subject, str)
        or not raw_subject.strip().isdigit()
    ):
        raise TokenValidationError("유효하지 않은 토큰 사용자 정보입니다.")

    user_id = int(raw_subject.strip())
    if user_id <= 0:
        raise TokenValidationError("유효하지 않은 토큰 사용자 정보입니다.")

    raw_exp = payload.get("exp")
    if isinstance(raw_exp, (int, float)):
        exp_timestamp = float(raw_exp)
    else:
        raise TokenValidationError("유효하지 않은 토큰 만료 정보입니다.")

    return user_id, exp_timestamp
