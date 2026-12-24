from datetime import datetime

from pydantic import BaseModel


class MessageCreate(BaseModel):
    content: str
    sender_id: int | None = None
    parent_message_id: int | None = None


class MessageResponse(BaseModel):
    id: int
    channel_id: int
    sender_id: int
    sender_name: str
    sender_employee_no: str
    message_type: str
    content: str
    parent_message_id: int | None
    is_edited: bool
    edited_at: datetime | None
    is_deleted: bool
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    next_cursor: int | None
    has_more: bool
