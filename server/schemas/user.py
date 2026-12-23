from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    # The name shown in the app: the user's own choice, else Telegram's first_name.
    display_name: str
    username: str | None
    photo_url: str | None


def user_out(user: Any, display_name: str | None = None) -> UserOut:
    """A user with her chosen display name, falling back to Telegram's first_name."""
    return UserOut(
        id=user.id,
        first_name=user.first_name,
        display_name=display_name or user.first_name,
        username=user.username,
        photo_url=user.photo_url,
    )


class ClubOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    locale: str
    timezone: str
    # The linked group, when there is one. Null until an admin links the club to a chat.
    tg_chat_id: int | None


class ClubBrief(ClubOut):
    """A club as the chooser shows it: no invite code, nothing sensitive."""


class ChooserResponse(BaseModel):
    """What the app opens with: the user, the clubs she belongs to, and whether she may
    create one. Pure database work — no Telegram call, so the chooser renders even when
    Telegram is unreachable."""

    user: UserOut
    clubs: list[ClubBrief]
    can_create: bool


class SessionRequest(BaseModel):
    # A real initData is well under 1 KiB; these endpoints are unauthenticated and HMAC the body.
    init_data: str = Field(max_length=4096)


class SelectClubRequest(SessionRequest):
    club_id: int


class SessionResponse(BaseModel):
    user: UserOut
    club: ClubOut
    # Every club she belongs to and whether she may add another: the switcher needs both
    # without re-posting initData.
    clubs: list[ClubBrief]
    can_create: bool
    is_admin: bool
    locale: str
    # The user's own zone when she chose one, else the club's, for display only: the server
    # turns a typed wall-clock time into an instant on the club's zone, so nothing on the
    # client computes with this.
    timezone: str
    token: str


def _clean_timezone(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("empty time zone")
    return value


class CreateClubRequest(SessionRequest):
    title: str = Field(min_length=1, max_length=100)
    locale: Literal["en", "uk"]
    timezone: str = Field(min_length=1, max_length=64)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("empty title")
        return value

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str) -> str:
        return _clean_timezone(value)


class JoinClubRequest(SessionRequest):
    # The `join_<code>` part of the invite link's startapp parameter.
    code: str = Field(min_length=1, max_length=128)


class JoinResponse(BaseModel):
    club: ClubOut


class ClubPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    locale: Literal["en", "uk"] | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("empty title")
        return value

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        return value if value is None else _clean_timezone(value)


class ClubSettingsOut(BaseModel):
    """The admin view of the current club: settings plus the invite code and link status."""

    id: int
    title: str
    locale: str
    timezone: str
    invite_code: str | None
    # The full `startapp=join_<code>` link, ready to share. Null only if the bot username
    # could not be resolved right now; the invite code is still returned.
    invite_link: str | None
    tg_chat_id: int | None
    # The linked group's Telegram title, when it is linked and the bot still has an
    # installation row for it; null otherwise (unlinked, or linked but the bot was removed).
    linked_chat_title: str | None


class LinkChatRequest(BaseModel):
    # Null unlinks the current club; an id links it to that chat (the bot must be present
    # there and no other club may already hold it).
    tg_chat_id: int | None


class LinkableChat(BaseModel):
    """A chat the bot is present in and the caller administers — a linking candidate."""

    tg_chat_id: int
    title: str


class UserSettingsOut(BaseModel):
    """The caller's effective preferences, with fallbacks already applied."""

    locale: str
    timezone: str
    display_name: str


class UserSettingsPatch(BaseModel):
    locale: Literal["en", "uk"] | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=100)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        return value if value is None else _clean_timezone(value)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()
