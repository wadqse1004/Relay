from pydantic import BaseModel


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class CurrentUserResponse(BaseModel):
    id: int
    employee_no: str
    name: str
    email: str
    department_id: int | None
    department_name: str | None
    roles: list[str]
