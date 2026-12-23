from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.mention import MentionInput


class IssueCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    application_id: int
    issue_type: str = Field(min_length=1, max_length=50)
    priority: str = Field(min_length=1, max_length=50)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    reporter_id: int
    assignee_id: int | None = None
    due_date: date | None = None


class IssueUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    issue_type: str | None = Field(default=None, min_length=1, max_length=50)
    status: str | None = Field(default=None, min_length=1, max_length=50)
    priority: str | None = Field(default=None, min_length=1, max_length=50)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1)
    assignee_id: int | None = None
    due_date: date | None = None


class IssueListResponse(BaseModel):
    id: int
    issue_no: str

    application_id: int
    application_code: str
    application_name: str

    issue_type_id: int
    issue_type_code: str
    issue_type_name: str

    status_id: int
    status_code: str
    status_name: str

    priority_id: int
    priority_code: str
    priority_name: str

    title: str

    reporter_id: int
    reporter_name: str

    assignee_id: int | None
    assignee_name: str | None

    due_date: date | None
    resolved_at: datetime | None
    closed_at: datetime | None

    is_active: bool
    created_at: datetime
    updated_at: datetime


class IssueDetailResponse(IssueListResponse):
    description: str
    created_by: int | None
    updated_by: int | None


class IssueCommentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # TODO: JWT 인증 사용자 정보 연동 전 임시 입력 (IssueCreate.reporter_id와 동일 패턴)
    author_id: int
    content: str = Field(min_length=1)
    is_internal: bool = False
    mentions: list[MentionInput] = Field(default_factory=list)


class IssueCommentResponse(BaseModel):
    id: int
    issue_id: int
    author_id: int
    author_name: str
    content: str
    is_internal: bool
    is_active: bool
    mentioned_user_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class IssueHistoryResponse(BaseModel):
    id: int
    issue_id: int
    actor_id: int | None
    actor_name: str | None
    action: str
    field_name: str | None
    before_value: str | None
    after_value: str | None
    comment: str | None
    created_at: datetime
