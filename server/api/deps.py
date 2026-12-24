"""FastAPI dependencies every authenticated endpoint declares.

The access JWT carries only the user id. Club-scoped endpoints also require `X-Club-Id`; the
membership row behind it is checked on every request, so removing someone from a club ends her
access at once. Rights come from `club_members.role` and `clubs.owner_id`, never from Telegram.
"""

from dataclasses import dataclass
from typing import Iterator

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.permissions import has_permission, permissions_for
from server.auth.tokens import decode_token
from server.config import Settings, get_settings
from server.db.models import Club, ClubMember, User
from server.db.session import get_session


@dataclass(frozen=True)
class Caller:
    """The authenticated user and, for a club route, her club and membership.

    It iterates as `(user, club)` so existing endpoint code keeps destructuring two values,
    while permission checks can reach `.member` and `.role`.
    """

    user: User
    club: Club
    member: ClubMember

    def __iter__(self) -> Iterator[User | Club]:
        yield self.user
        yield self.club

    @property
    def role(self) -> str:
        # `clubs.owner_id` is the source of truth for ownership; the membership role mirrors it.
        return "owner" if self.club.owner_id == self.user.id else self.member.role

    @property
    def permissions(self) -> list[str]:
        return list(permissions_for(self.role))


async def current_account(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    """The user behind a valid bearer token, for routes that need no club."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        user_id, issued_at = decode_token(settings, token)
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="invalid token") from None
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="unknown user")
    if user.tokens_valid_after is not None and issued_at < int(user.tokens_valid_after.timestamp()):
        raise HTTPException(status_code=401, detail="token revoked")
    return user


async def current_user(
    user: User = Depends(current_account),
    x_club_id: int | None = Header(default=None, alias="X-Club-Id"),
    session: AsyncSession = Depends(get_session),
) -> Caller:
    """The caller's `(User, Club, ClubMember)`, from the bearer token and `X-Club-Id`."""
    if x_club_id is None:
        raise HTTPException(status_code=400, detail="X-Club-Id header is required")
    club = await session.get(Club, x_club_id)
    member = await session.get(ClubMember, (x_club_id, user.id))
    if club is None or member is None:
        raise HTTPException(status_code=403, detail="not a member of the club")
    return Caller(user=user, club=club, member=member)


def require_permission(permission: str):
    """A dependency factory for endpoints that need one club permission."""

    async def dependency(caller: Caller = Depends(current_user)) -> Caller:
        if not has_permission(caller.role, permission):
            raise HTTPException(status_code=403, detail="permission required")
        return caller

    return dependency
