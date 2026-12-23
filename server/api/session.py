"""Opening the app: who am I, which clubs may I enter, and a club-scoped session for one.

`initData` is a credential on these endpoints only, presented once per entry into the app.
Everything after carries the short-lived JWT issued here as `Authorization: Bearer <token>`.

The chooser is pure database work: the clubs a user belongs to (a `club_users` row each),
with no Telegram call, so it renders even when Telegram is unreachable. Joining a club is a
separate step (`POST /api/clubs/join` with an invite code); creating one is gated on
`users.is_club_creator` (`POST /api/clubs`).
"""

import logging
import time

import jwt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.dev_user import fake_user
from server.auth.init_data import InvalidInitData, TelegramUser, parse_init_data
from server.auth.membership import is_admin_of
from server.config import Settings, get_settings
from server.db.models import Club, ClubUser, User
from server.db.queries.clubs import clubs_for_user, get_club_by_chat
from server.db.queries.settings import get_user_settings
from server.db.queries.users import get_club_user, upsert_club_user, upsert_user
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.user import (
    ChooserResponse,
    ClubBrief,
    SelectClubRequest,
    SessionRequest,
    SessionResponse,
    UserOut,
    user_out,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["session"])

TOKEN_TTL_SECONDS = 6 * 60 * 60
JWT_ALGORITHM = "HS256"


def issue_token(settings: Settings, user: User, club_id: int) -> str:
    claims = {
        "sub": str(user.id),
        "user_id": user.id,
        "club_id": club_id,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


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


async def session_payload(
    settings: Settings, user: User, club: Club, club_user: ClubUser, session: AsyncSession
) -> SessionResponse:
    """The club-scoped session every entry point returns: token, resolved locale, admin flag."""
    preferences = await get_user_settings(session, user.id)
    clubs = await clubs_for_user(session, user.id)
    return SessionResponse(
        user=user_out(user, preferences.get("display_name")),
        club=ClubBrief.model_validate(club),
        clubs=[ClubBrief.model_validate(row) for row in clubs],
        can_create=user.is_club_creator,
        # Telegram for a linked club (the fake user gets no special treatment: it is an admin
        # only if Telegram says its id is one); the stored role for a club with no linked group.
        is_admin=await is_admin_of(club, club_user, user.tg_user_id),
        locale=resolve_locale(
            preferences.get("locale"), user.language_code, club.locale
        ),
        timezone=preferences.get("timezone") or club.timezone,
        token=issue_token(settings, user, club.id),
    )


@router.post("/session", response_model=ChooserResponse)
async def open_session(
    body: SessionRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ChooserResponse:
    """The chooser: the user, her clubs, and whether she may create one."""
    identity = resolve_identity(body.init_data, settings)
    user = await upsert_user(session, identity)
    await session.commit()
    clubs = await clubs_for_user(session, user.id)
    preferences = await get_user_settings(session, user.id)
    return ChooserResponse(
        user=user_out(user, preferences.get("display_name")),
        clubs=[ClubBrief.model_validate(club) for club in clubs],
        can_create=user.is_club_creator,
    )


@router.post("/session/club", response_model=SessionResponse)
async def select_club(
    body: SelectClubRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    """Enter a club the caller already belongs to; 403 when she does not."""
    identity = resolve_identity(body.init_data, settings)
    # Membership is checked before any row is written: a stranger's user row must never appear.
    existing = await session.scalar(select(User).where(User.tg_user_id == identity.id))
    club = await session.get(Club, body.club_id)
    club_user = (
        await get_club_user(session, body.club_id, existing.id) if existing else None
    )
    if club is None or club_user is None:
        # She authenticated fine; she is just not a member of this club. The chooser only
        # offers clubs she belongs to, so this is a stale client or a forged id.
        raise HTTPException(status_code=403, detail="not a member of the club")
    user = await upsert_user(session, identity)
    # Opening refreshes last_seen_at, and nothing else: locale and role are the member's own.
    club_user = await upsert_club_user(session, club.id, user.id)
    await session.commit()
    return await session_payload(settings, user, club, club_user, session)
