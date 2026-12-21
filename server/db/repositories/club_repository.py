"""Repository for Club model operations."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Club


class ClubRepository:
    """Repository for Club model operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, club_id: int) -> Club | None:
        """Get club by primary key ID."""
        return await self.session.get(Club, club_id)

    async def get_by_tg_chat_id(self, tg_chat_id: int) -> Club | None:
        """Get club by Telegram chat ID."""
        result = await self.session.execute(
            select(Club).where(Club.tg_chat_id == tg_chat_id)
        )
        return result.scalar_one_or_none()

    async def create(self, tg_chat_id: int, title: str, 
                     locale: str = "en", timezone: str = "UTC") -> Club:
        """Create a new club."""
        club = Club(tg_chat_id=tg_chat_id, title=title, locale=locale, timezone=timezone)
        self.session.add(club)
        await self.session.flush()
        return club

    async def exists(self, tg_chat_id: int) -> bool:
        """Check if club exists."""
        result = await self.session.execute(
            select(Club).where(Club.tg_chat_id == tg_chat_id)
        )
        return result.scalar_one_or_none() is not None

    async def update(self, club: Club, **kwargs) -> Club:
        """Update club fields."""
        for key, value in kwargs.items():
            if hasattr(club, key) and value is not None:
                setattr(club, key, value)
        await self.session.flush()
        return club
