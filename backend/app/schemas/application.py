from pydantic import BaseModel, ConfigDict


class ApplicationResponse(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    owner_department_id: int | None
    current_version: str | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)
