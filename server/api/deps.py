"""FastAPI dependencies every authenticated endpoint declares: who is calling, and whether she
may administer the club.

Access is a `club_users` row: an invite link (or any other join) is what lets someone into a
club — Telegram group membership is no longer required to open the app. Admin rights are a
different question, answered by `server.auth.membership.is_admin_of`: Telegram `getChatMember`
for a club linked to a group, the stored `club_users.role` for a club with no linked group.
"""

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.session import JWT_ALGORITHM
from server.auth.membership import is_admin_of
from server.config import Settings, get_settings
from server.db.models import Club, ClubUser, User
from server.db.session import get_session


async def current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> tuple[User, Club]:
    """The caller's `(User, Club)`, from the bearer token. 401 on anything unusable.

    The token is only as good as the membership behind it: if the `club_users` row is gone
    (removed from the club), the token stops working at once, membership cache or not.
    """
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
    return user, club


async def require_admin(
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> tuple[User, Club]:
    """Every admin endpoint declares this. Nothing the client sends influences the answer:
    the user comes from our own JWT and the rights from Telegram (linked club) or the stored
    membership role (unlinked club), checked on every call."""
    user, club = caller
    club_user = await session.get(ClubUser, (club.id, user.id))
    if not await is_admin_of(club, club_user, user.tg_user_id):
        raise HTTPException(status_code=403, detail="admin rights required")
    return user, club
