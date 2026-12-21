"""Opening the app: choose a club, then get a club-scoped session.

`initData` is a credential here only. The first call lists what the person may enter: clubs
whose bot installation is active and where Telegram says she is a member, plus pending chats
only where Telegram says she is an admin. Selecting a configured club re-checks membership and
issues the short-lived JWT every later endpoint takes as `Authorization: Bearer <token>`.
"""

import logging
import time

import jwt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.dev_user import fake_user
from server.auth.init_data import InvalidInitData, TelegramUser, parse_init_data
from server.auth.membership import has_access, is_admin
from server.config import Settings, get_settings
from server.db.models import ChatInstallation, Club, ClubUser, User
from server.db.queries.clubs import active_club_for_selection
from server.db.queries.installations import active_installations
from server.db.queries.users import upsert_club_user, upsert_user
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.user import (
    ChooserResponse,
    ClubOption,
    ClubOut,
    SelectClubRequest,
    SessionRequest,
    SessionResponse,
    UserOut,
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
    settings: Settings, user: User, club: Club, club_user: ClubUser
) -> SessionResponse:
    return SessionResponse(
        user=UserOut.model_validate(user),
        club=ClubOut.model_validate(club),
        # From Telegram, never from anything the client sent. The development fake user gets
        # no special treatment: it is an admin only if Telegram says its id is one.
        is_admin=await is_admin(club, user.tg_user_id),
        locale=resolve_locale(club_user.locale, club.locale),
        timezone=club.timezone,
        token=issue_token(settings, user, club.id),
    )


@router.post("/session", response_model=ChooserResponse)
async def choose_club(
    body: SessionRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ChooserResponse:
    """What this person may enter. Pending chats appear only to their current Telegram admins."""
    identity = resolve_identity(body.init_data, settings)
    options: list[ClubOption] = []
    for installation in await active_installations(session):
        if installation.club_id is None:
            probe = Club(tg_chat_id=installation.tg_chat_id, title=installation.title)
            if await is_admin(probe, identity.id):
                options.append(
                    ClubOption(kind="pending", id=installation.id, title=installation.title)
                )
            continue
        club = await session.get(Club, installation.club_id)
        if club is not None and await has_access(club, identity.id):
            options.append(ClubOption(kind="club", id=club.id, title=club.title))
    return ChooserResponse(options=options)


@router.post("/session/club", response_model=SessionResponse)
async def select_club(
    body: SelectClubRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    identity = resolve_identity(body.init_data, settings)
    club = await active_club_for_selection(session, body.club_id)
    if club is None:
        raise HTTPException(status_code=404, detail="no such club")
    # Before the upserts, so a stranger's row is never written. 403, not 401: she authenticated
    # fine, she is just not in the club.
    if not await has_access(club, identity.id):
        raise HTTPException(status_code=403, detail="not a member of the club")
    user = await upsert_user(session, identity)
    club_user = await upsert_club_user(session, club.id, user.id)
    await session.commit()
    return await session_payload(settings, user, club, club_user)
