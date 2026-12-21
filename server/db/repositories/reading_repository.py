"""Repository for Reading model operations."""

from datetime import date
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Reading


class ReadingRepository:
    """Repository for Reading model operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, club_id: int, book_id: int, status: str = "planned",
                     starts_on: date | None = None, ends_on: date | None = None,
                     discussion_at: date | None = None, group_label: str | None = None) -> Reading:
        """Create a new reading."""
        reading = Reading(
            club_id=club_id, book_id=book_id, status=status,
            starts_on=starts_on, ends_on=ends_on,
            discussion_at=discussion_at, group_label=group_label
        )
        self.session.add(reading)
        await self.session.flush()
        return reading

    async def get_by_id(self, reading_id: int) -> Reading | None:
        """Get reading by primary key ID."""
        return await self.session.get(Reading, reading_id)

    async def get_by_book_and_club(self, book_id: int, club_id: int) -> Reading | None:
        """Get reading by book and club."""
        result = await self.session.execute(
            select(Reading).where(Reading.book_id == book_id, Reading.club_id == club_id)
        )
        return result.scalar_one_or_none()

    async def update_status(self, reading: Reading, status: str) -> Reading:
        """Update reading status."""
        reading.status = status
        await self.session.flush()
        return reading

    async def get_active_club_readings(self, club_id: int) -> list[Reading]:
        """Get all active readings for a club."""
        result = await self.session.execute(
            select(Reading).where(Reading.club_id == club_id, Reading.status.in_(["planned", "active"]))
        )
        return list(result.scalars().all())
