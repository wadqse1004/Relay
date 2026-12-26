from datetime import datetime

from pydantic import BaseModel, Field


class MessageCreate(BaseModel):
    content: str
    sender_id: int | None = None
    parent_message_id: int | None = None


class MessageUpdate(BaseModel):
    content: str


class MessageReactionRequest(BaseModel):
    emoji: str


class MessageReactionSummary(BaseModel):
    emoji: str
    count: int
    reacted_by_me: bool = False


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
    reply_count: int = 0
    reactions: list[MessageReactionSummary] = Field(default_factory=list)


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    next_cursor: int | None
    has_more: bool


class ThreadReplyCreate(BaseModel):
    content: str
    sender_id: int | None = None


class ThreadReplyListResponse(BaseModel):
    parent_message: MessageResponse
    items: list[MessageResponse]
    next_cursor: int | None
    has_more: bool


class MessageReactionMutationResponse(BaseModel):
    channel_id: int
    message_id: int
    parent_message_id: int | None
    emoji: str
    reacted_by_me: bool
    reactions: list[MessageReactionSummary] = Field(default_factory=list)
