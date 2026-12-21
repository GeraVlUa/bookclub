"""Repository for User model operations.

Encapsulates all database operations for the User table, providing a clean
abstraction layer for the API endpoints and services.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import User


class UserRepository:
    """Repository for User model operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: int) -> User | None:
        """Get user by primary key ID."""
        return await self.session.get(User, user_id)

    async def get_by_tg_id(self, tg_user_id: int) -> User | None:
        """Get user by Telegram user ID."""
        result = await self.session.execute(
            select(User).where(User.tg_user_id == tg_user_id)
        )
        return result.scalar_one_or_none()

    async def create(self, tg_user_id: int, first_name: str, 
                     username: str | None = None, 
                     photo_url: str | None = None) -> User:
        """Create a new user."""
        user = User(tg_user_id=tg_user_id, first_name=first_name,
                    username=username, photo_url=photo_url)
        self.session.add(user)
        await self.session.flush()
        return user

    async def update(self, user: User, **kwargs) -> User:
        """Update user fields."""
        for key, value in kwargs.items():
            if hasattr(user, key) and value is not None:
                setattr(user, key, value)
        await self.session.flush()
        return user

    async def exists(self, tg_user_id: int) -> bool:
        """Check if user exists."""
        result = await self.session.execute(
            select(User).where(User.tg_user_id == tg_user_id)
        )
        return result.scalar_one_or_none() is not None
