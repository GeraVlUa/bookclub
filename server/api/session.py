"""POST /api/session and the dependency every later endpoint uses to learn who is calling.

`initData` is a credential on this one endpoint only, presented once per entry into the app.
Everything after it carries the short-lived JWT issued here as `Authorization: Bearer <token>`.
"""

import logging
import time

import jwt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.dev_user import fake_user
from server.auth.init_data import InvalidInitData, TelegramUser, parse_init_data
from server.auth.membership import has_access, is_admin
from server.config import Settings, get_settings
from server.db.models import Club, Member
from server.db.queries.members import upsert_member
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.member import MemberOut, SessionRequest, SessionResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

TOKEN_TTL_SECONDS = 6 * 60 * 60
JWT_ALGORITHM = "HS256"


def issue_token(settings: Settings, member: Member) -> str:
    claims = {
        "sub": str(member.id),
        "member_id": member.id,
        "club_id": member.club_id,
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


async def club_for_new_sessions(session: AsyncSession) -> Club:
    # One club for now (design doc, decision 3: club_id everywhere is preparation, not a
    # feature). The club is whichever the bot was first added to.
    club = await session.scalar(select(Club).order_by(Club.id).limit(1))
    if club is None:
        raise HTTPException(status_code=503, detail="the bot has not been added to a club yet")
    return club


@router.post("/session", response_model=SessionResponse)
async def create_session(
    body: SessionRequest,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SessionResponse:
    user = resolve_identity(body.init_data, settings)
    club = await club_for_new_sessions(session)
    # Before the upsert, so a stranger's row is never written. 403, not 401: she authenticated
    # fine, she is just not in the club.
    if not await has_access(club, user.id):
        raise HTTPException(status_code=403, detail="not a member of the club")
    member = await upsert_member(session, club.id, user)
    await session.commit()
    return SessionResponse(
        member=MemberOut.model_validate(member),
        # From Telegram, never from anything the client sent. The development fake user gets
        # no special treatment: it is an admin only if Telegram says its id is one.
        is_admin=await is_admin(club, member.tg_user_id),
        locale=resolve_locale(member.locale, club.locale),
        timezone=club.timezone,
        token=issue_token(settings, member),
    )
