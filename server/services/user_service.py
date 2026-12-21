"""Service layer for user operations.

Contains business logic for user management, using repositories for DB access.
"""

from typing import Optional

from fastapi import HTTPException

from server.db.models import User
from server.db.repositories.user_repository import UserRepository


class UserService:
    """Service for user management business logic."""

    def __init__(self, user_repository: UserRepository):
        self.user_repository = user_repository

    async def get_or_create(self, session, tg_user_id: int, first_name: str,
                           username: str | None = None, 
                           photo_url: str | None = None) -> User:
        """Get existing user or create new one."""
        user = await self.user_repository.get_by_tg_id(tg_user_id)
        if user is None:
            user = await self.user_repository.create(
                session, tg_user_id, first_name, username, photo_url
            )
        else:
            # Update profile if needed
            updated = False
            if user.first_name != first_name:
                user = await self.user_repository.update(user, first_name=first_name)
                updated = True
            if user.username != username:
                user = await self.user_repository.update(user, username=username)
                updated = True
            if user.photo_url != photo_url:
                user = await self.user_repository.update(user, photo_url=photo_url)
                updated = True
            if not updated:
                # Still return the user, just in case
                pass
        return user

    async def get_profile(self, session, tg_user_id: int) -> Optional[User]:
        """Get user profile by Telegram ID."""
        return await self.user_repository.get_by_tg_id(tg_user_id)

    async def update_profile(self, session, user: User, **kwargs) -> User:
        """Update user profile fields."""
        return await self.user_repository.update(user, **kwargs)
