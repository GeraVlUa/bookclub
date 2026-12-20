"""FastAPI dependencies every authenticated endpoint declares: who is calling, and whether she
may administer the club. The rights themselves come from `server.auth.membership`."""

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.session import JWT_ALGORITHM
from server.auth.membership import has_access, is_admin
from server.config import Settings, get_settings
from server.db.models import Club, Member
from server.db.session import get_session


async def current_member(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> tuple[Member, Club]:
    """The caller's `(Member, Club)`, from the bearer token. 401 on anything unusable."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "member_id", "club_id"]},
        )
        member_id, club_id = int(claims["member_id"]), int(claims["club_id"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="invalid token") from None
    member = await session.get(Member, member_id)
    club = await session.get(Club, club_id)
    if member is None or club is None or member.club_id != club.id:
        raise HTTPException(status_code=401, detail="unknown member")
    # The token outlives the 5-minute cache by hours: check on every request, so removal from
    # the group takes effect within one cache window rather than at token expiry.
    if not await has_access(club, member.tg_user_id):
        raise HTTPException(status_code=403, detail="not a member of the club")
    return member, club


async def require_admin(
    caller: tuple[Member, Club] = Depends(current_member),
) -> tuple[Member, Club]:
    """Every admin endpoint declares this. Nothing the client sends influences the answer:
    the member comes from our own JWT and the rights from Telegram, on every call."""
    member, club = caller
    if not await is_admin(club, member.tg_user_id):
        raise HTTPException(status_code=403, detail="admin rights required")
    return member, club
