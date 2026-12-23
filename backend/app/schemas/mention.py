from typing import Literal

from pydantic import BaseModel


MentionTargetType = Literal["USER", "DEPARTMENT", "ALL"]


class MentionTargetItem(BaseModel):
    target_type: MentionTargetType
    target_id: int | None = None
    label: str
    department_name: str | None = None


class MentionInput(BaseModel):
    target_type: MentionTargetType
    target_id: int | None = None
