"""Users endpoints.

- GET /api/users/me - the caller's own profile
- GET /api/users/{user_id} - a profile lookup, for any signed-in caller

Both sit behind the session token: profiles are Telegram names and photos, not public data.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user
from server.db.models import Club, User
from server.db.session import get_session
from server.schemas.user import UserOut

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
async def get_me(caller: tuple[User, Club] = Depends(current_user)) -> UserOut:
    user, _club = caller
    return UserOut.model_validate(user)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: int,
    _caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    return UserOut.model_validate(user)
