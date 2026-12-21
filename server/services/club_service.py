"""Service layer for club operations.

Contains business logic for club management, using repositories for DB access.
"""

from typing import Optional

from fastapi import HTTPException

from server.db.models import Club
from server.db.repositories.club_repository import ClubRepository


class ClubService:
    """Service for club management business logic."""

    def __init__(self, club_repository: ClubRepository):
        self.club_repository = club_repository

    async def get_or_create(self, session, tg_chat_id: int, title: str,
                            locale: str = "en", timezone: str = "UTC") -> Club:
        """Get existing club or create new one."""
        club = await self.club_repository.get_by_tg_chat_id(tg_chat_id)
        if club is None:
            club = await self.club_repository.create(session, tg_chat_id, title, locale, timezone)
        else:
            # Update title if changed
            if club.title != title:
                club = await self.club_repository.update(club, title=title)
        return club

    async def get_profile(self, session, tg_chat_id: int) -> Optional[Club]:
        """Get club profile by chat ID."""
        return await self.club_repository.get_by_tg_chat_id(tg_chat_id)

    async def update_profile(self, session, club: Club, **kwargs) -> Club:
        """Update club profile fields."""
        return await self.club_repository.update(club, **kwargs)
