from datetime import datetime

from pydantic import BaseModel


class NotificationResponse(BaseModel):
    id: int
    recipient_id: int
    sender_id: int | None
    notification_type: str
    notification_type_name: str
    title: str
    message: str
    entity_type: str
    entity_id: int
    channel_id: int | None = None
    parent_message_id: int | None = None
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class NotificationUnreadCountResponse(BaseModel):
    unread_count: int


class NotificationReadResponse(BaseModel):
    id: int
    recipient_id: int
    is_read: bool
    read_at: datetime | None


class NotificationReadAllResponse(BaseModel):
    recipient_id: int
    updated_count: int
    read_at: datetime
