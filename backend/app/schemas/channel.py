from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChannelCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    channel_type: str = Field(default="PUBLIC", min_length=1, max_length=50)
    member_ids: list[int] = Field(default_factory=list)
    creator_id: int | None = None


class ChannelResponse(BaseModel):
    id: int
    name: str
    description: str | None
    channel_type: str
    channel_type_name: str
    is_archived: bool
    archived_at: datetime | None
    is_active: bool
    member_count: int
    is_member: bool
    my_role: str | None
    last_read_message_id: int | None = None
    unread_count: int = 0
    created_by: int | None
    created_at: datetime
    updated_at: datetime


class ChannelMemberAddRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    user_id: int | None = None
    role: str = Field(default="MEMBER", min_length=1, max_length=50)


class ChannelMemberResponse(BaseModel):
    id: int
    channel_id: int
    user_id: int
    user_name: str
    employee_no: str
    department_name: str | None
    role: str
    role_name: str
    joined_at: datetime
    last_read_message_id: int | None
    last_read_at: datetime | None


class ChannelMemberRemoveResponse(BaseModel):
    channel_id: int
    user_id: int
    removed: bool
    left_at: datetime
    channel_archived: bool = False


class ChannelReadUpdateRequest(BaseModel):
    message_id: int = Field(ge=1)
    user_id: int | None = None


class ChannelReadUpdateResponse(BaseModel):
    channel_id: int
    user_id: int
    last_read_message_id: int
    last_read_at: datetime
    updated: bool
