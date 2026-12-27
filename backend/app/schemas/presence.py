from typing import Literal

from pydantic import BaseModel


PresenceStatusType = Literal["ONLINE", "OFFLINE"]


class PresenceItem(BaseModel):
    user_id: int
    status: PresenceStatusType
    last_seen_at: str | None = None
    revision: int | None = None
    generation: int | None = None


class PresenceSnapshotResponse(BaseModel):
    items: list[PresenceItem]
    server_time: str
    generation: int | None = None
