from pydantic import BaseModel, ConfigDict


class CommonCodeResponse(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    sort_order: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)
