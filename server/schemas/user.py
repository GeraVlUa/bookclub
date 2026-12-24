from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    photo_url: str | None = None


def user_out(user: Any, telegram: Any | None = None) -> UserOut:
    """A user's public profile; Telegram username/photo come from her linked provider."""
    return UserOut(
        id=user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        username=getattr(telegram, "username", None),
        photo_url=getattr(telegram, "photo_url", None),
    )


class AccountOut(BaseModel):
    email: str | None
    email_verified: bool
    telegram_linked: bool


class ClubOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    locale: str
    timezone: str
    owner_id: int
    # The linked group, when there is one. Null until a group is linked to the club.
    tg_chat_id: int | None


class ClubBrief(ClubOut):
    """A club as the chooser shows it: no invite code, nothing sensitive."""


class ChooserResponse(BaseModel):
    """What the app opens with: the user and the clubs she belongs to. Pure database work."""

    user: UserOut
    clubs: list[ClubBrief]


class OpenedSessionOut(ChooserResponse):
    """A successful sign-in: the chooser plus the bearer JWT for every other API call."""

    token: str


class SessionRequest(BaseModel):
    # A real initData is well under 1 KiB; these endpoints are unauthenticated and HMAC the body.
    init_data: str = Field(max_length=4096)


class SelectClubRequest(BaseModel):
    club_id: int


class SessionResponse(BaseModel):
    user: UserOut
    club: ClubOut
    # Every club she belongs to, for the switcher.
    clubs: list[ClubBrief]
    role: Literal["owner", "moderator", "member"]
    permissions: list[str]
    locale: str
    # The user's own zone when she chose one, else the club's, for display only.
    timezone: str


def _clean_timezone(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("empty time zone")
    return value


class CreateClubRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    locale: Literal["en", "ua"]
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


class JoinClubRequest(BaseModel):
    # The `join_<code>` part of the invite link's startapp parameter (or `?join=<code>`).
    code: str = Field(min_length=1, max_length=128)


class JoinResponse(BaseModel):
    club: ClubOut


class ClubPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    locale: Literal["en", "ua"] | None = None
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
    """The club's settings view: invite code and links, plus linked group status."""

    id: int
    title: str
    locale: str
    timezone: str
    owner_id: int
    invite_code: str | None
    # The full `startapp=join_<code>` link, ready to share. Null only if the bot username
    # could not be resolved right now; the invite code is still returned.
    invite_link: str | None
    # The ordinary browser link: https://<PUBLIC_URL>/?join=<code>.
    web_invite_link: str | None
    tg_chat_id: int | None
    # The linked group's Telegram title, when it is linked and the bot still has an
    # installation row for it; null otherwise (unlinked, or linked but the bot was removed).
    linked_chat_title: str | None


class LinkChatRequest(BaseModel):
    # Null unlinks the current club; an id links it to that chat (the bot must be present
    # there and no other club may already hold it).
    tg_chat_id: int | None


class LinkableChat(BaseModel):
    """A chat the bot is present in and the caller's linked Telegram account administers."""

    tg_chat_id: int
    title: str


class ClubMemberOut(BaseModel):
    user_id: int
    first_name: str
    last_name: str | None
    username: str | None
    photo_url: str | None
    role: Literal["owner", "moderator", "member"]


class ClubMemberPatch(BaseModel):
    # Ownership changes through `/clubs/current/ownership`, never through a role patch.
    role: Literal["moderator", "member"]


class ClubOwnerIn(BaseModel):
    user_id: int


class UserSettingsOut(BaseModel):
    """The caller's effective preferences, with fallbacks already applied."""

    locale: str
    timezone: str
    first_name: str
    last_name: str | None


class UserSettingsPatch(BaseModel):
    locale: Literal["en", "ua"] | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str | None) -> str | None:
        return value if value is None else _clean_timezone(value)

    @field_validator("first_name")
    @classmethod
    def _first_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("empty first name")
        return value

    @field_validator("last_name")
    @classmethod
    def _last_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None
