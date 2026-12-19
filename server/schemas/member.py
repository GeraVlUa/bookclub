from pydantic import BaseModel, ConfigDict


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    username: str | None
    photo_url: str | None


class SessionRequest(BaseModel):
    init_data: str


class SessionResponse(BaseModel):
    member: MemberOut
    is_admin: bool
    locale: str
    token: str
