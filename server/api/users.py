"""Users endpoints.

Provides operations for managing global user profiles and looking up users by Telegram ID.

Endpoints:
- GET /api/users/me - get current user profile
- GET /api/users/{user_id} - get user by Telegram ID
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user
from server.db.models import User
from server.db.session import get_session
from server.schemas.user import UserOut

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserOut)
async def get_me(caller: tuple[User, ...] = Depends(current_user)) -> UserOut:
    user = caller[0]
    return UserOut.model_validate(user)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: int, session: AsyncSession = Depends(get_session)) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    return UserOut.model_validate(user)
