from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    username: str | None
    photo_url: str | None


class ClubOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    locale: str
    timezone: str


class ClubOption(BaseModel):
    kind: Literal["club", "pending"]
    id: int
    title: str


class ChooserResponse(BaseModel):
    options: list[ClubOption]


class SessionRequest(BaseModel):
    init_data: str = Field(max_length=4096)


class SelectClubRequest(SessionRequest):
    club_id: int


class SessionResponse(BaseModel):
    user: UserOut
    club: ClubOut
    is_admin: bool
    locale: str
    timezone: str
    token: str


class ClubPatch(BaseModel):
    title: str | None = None
    locale: Literal["en", "uk"] | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        return value if value is None else _valid_timezone(value)


def _valid_timezone(value: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError("unknown time zone") from None
    return value


class CreateClubRequest(SessionRequest):
    installation_id: int
    title: Literal["en", "uk"]
    timezone: str = Field(min_length=1, max_length=64)
