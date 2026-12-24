"""Opening the app: who am I, and which club am I in.

Telegram entry posts signed `initData` once and receives a user-only JWT plus the chooser.
Browser entry uses `/api/auth/*`. Everything after carries that JWT as
`Authorization: Bearer <token>`; club-scoped routes also carry `X-Club-Id`.

The chooser is pure database work: the clubs a user belongs to, with no Telegram call. Creating
or joining a club is a separate authenticated step.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_account
from server.auth.dev_user import fake_user
from server.auth.init_data import InvalidInitData, TelegramUser, parse_init_data
from server.auth.permissions import permissions_for
from server.auth.tokens import issue_token
from server.config import Settings, get_settings
from server.db.models import Club, ClubMember, User
from server.db.queries.clubs import clubs_for_user
from server.db.queries.settings import get_user_settings
from server.db.queries.users import (
    get_club_member,
    get_provider_for_user,
    upsert_telegram_user,
)
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.user import (
    ChooserResponse,
    ClubBrief,
    OpenedSessionOut,
    SelectClubRequest,
    SessionRequest,
    SessionResponse,
    user_out,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["session"])


def resolve_identity(init_data: str, settings: Settings) -> TelegramUser:
    """Who is calling: a validated Telegram user, or the development fake user.

    The fake user answers only an *empty* initData (a browser outside Telegram has none).
    A non-empty payload that fails validation is refused even with the bypass open, so a
    forged payload never turns into someone else's session.
    """
    if init_data == "":
        user = fake_user(settings)
        if user is not None:
            return user
    try:
        return parse_init_data(init_data, settings.bot_token.get_secret_value())
    except InvalidInitData:
        raise HTTPException(status_code=401, detail="invalid initData") from None


async def user_payload(session: AsyncSession, user: User) -> ChooserResponse:
    telegram = await get_provider_for_user(session, user.id, "telegram")
    preferences = await get_user_settings(session, user.id)
    clubs = await clubs_for_user(session, user.id)
    return ChooserResponse(
        user=user_out(user, telegram),
        clubs=[ClubBrief.model_validate(club) for club in clubs],
    )


async def club_payload(
    session: AsyncSession, user: User, club: Club, member: ClubMember
) -> SessionResponse:
    """The club-scoped session: role, permissions and resolved display preferences."""
    telegram = await get_provider_for_user(session, user.id, "telegram")
    preferences = await get_user_settings(session, user.id)
    clubs = await clubs_for_user(session, user.id)
    role = "owner" if club.owner_id == user.id else member.role
    return SessionResponse(
        user=user_out(user, telegram),
        club=ClubBrief.model_validate(club),
        clubs=[ClubBrief.model_validate(row) for row in clubs],
        role=role,  # type: ignore[arg-type]
        permissions=permissions_for(role),
        locale=resolve_locale(
            preferences.get("locale"),
            telegram.language_code if telegram is not None else None,
            club.locale,
        ),
        timezone=preferences.get("timezone") or club.timezone,
    )


@router.post("/session", response_model=OpenedSessionOut)
async def open_session(
    body: SessionRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpenedSessionOut:
    """Telegram entry: validate initData, upsert the user, answer with a JWT and the chooser."""
    identity = resolve_identity(body.init_data, settings)
    user = await upsert_telegram_user(session, identity)
    await session.commit()
    payload = await user_payload(session, user)
    return OpenedSessionOut(
        **payload.model_dump(),
        token=issue_token(settings, user.id, not_before=user.tokens_valid_after),
    )


@router.get("/session", response_model=OpenedSessionOut)
async def current_session(
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpenedSessionOut:
    """Restore a browser session from its stored JWT: the chooser plus a fresh access token."""
    payload = await user_payload(session, user)
    return OpenedSessionOut(
        **payload.model_dump(),
        token=issue_token(settings, user.id, not_before=user.tokens_valid_after),
    )


@router.post("/session/club", response_model=SessionResponse)
async def select_club(
    body: SelectClubRequest,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
) -> SessionResponse:
    """Enter a club the caller already belongs to; 403 when she does not."""
    club = await session.get(Club, body.club_id)
    member = await get_club_member(session, body.club_id, user.id)
    if club is None or member is None:
        raise HTTPException(status_code=403, detail="not a member of the club")
    return await club_payload(session, user, club, member)
