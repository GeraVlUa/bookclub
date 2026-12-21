"""FastAPI dependencies every authenticated endpoint declares: who is calling, and whether she
may administer the club. The rights themselves come from `server.auth.membership`."""

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.session import JWT_ALGORITHM
from server.auth.membership import has_access, is_admin
from server.config import Settings, get_settings
from server.db.models import Club, ClubUser, User
from server.db.session import get_session


async def current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> tuple[User, Club]:
    """The caller's `(User, Club)`, from the bearer token. 401 on anything unusable."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "user_id", "club_id"]},
        )
        user_id, club_id = int(claims["user_id"]), int(claims["club_id"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="invalid token") from None
    user = await session.get(User, user_id)
    club = await session.get(Club, club_id)
    club_user = await session.get(ClubUser, (club_id, user_id)) if user is not None else None
    if user is None or club is None or club_user is None:
        raise HTTPException(status_code=401, detail="unknown user")
    # The token outlives the 5-minute cache by hours: check on every request, so removal from
    # the group takes effect within one cache window rather than at token expiry.
    if not await has_access(club, user.tg_user_id):
        raise HTTPException(status_code=403, detail="not a member of the club")
    return user, club


async def require_admin(
    caller: tuple[User, Club] = Depends(current_user),
) -> tuple[User, Club]:
    """Every admin endpoint declares this. Nothing the client sends influences the answer:
    the user comes from our own JWT and the rights from Telegram, on every call. The stored
    `club_users.role` is deliberately not consulted."""
    user, club = caller
    if not await is_admin(club, user.tg_user_id):
        raise HTTPException(status_code=403, detail="admin rights required")
    return user, club
