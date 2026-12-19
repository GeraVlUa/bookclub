from pydantic import BaseModel, ConfigDict, Field


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    username: str | None
    photo_url: str | None


class SessionRequest(BaseModel):
    # A real initData is well under 1 KiB; this endpoint is unauthenticated and HMACs the body.
    init_data: str = Field(max_length=4096)


class SessionResponse(BaseModel):
    member: MemberOut
    is_admin: bool
    locale: str
    # The club's IANA zone, for display only: the server turns a typed wall-clock time into an
    # instant, so nothing on the client computes with this.
    timezone: str
    token: str
