from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class UserResponse(BaseModel):
    id: int
    employee_no: str
    email: str
    name: str
    birth_date: date | None
    department_id: int | None
    manager_id: int | None
    position_id: int | None
    job_title_id: int | None
    status_id: int | None
    join_date: date | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class UserDirectoryItem(BaseModel):
    """
    사내 구성원 조회 전용 디렉터리 응답.
    생년월일·이메일·비밀번호 해시·관리자 내부 ID 등 불필요한 개인정보/인증 정보를 노출하지 않는다.
    """

    id: int
    employee_no: str
    name: str
    department_id: int | None
    department_name: str | None
    roles: list[str] = Field(default_factory=list)
    is_active: bool = True