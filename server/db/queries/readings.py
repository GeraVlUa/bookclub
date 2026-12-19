"""Readings, always within one club.

A cancelled reading is kept (the club's history is its own) but it never happened: it is
`status = 'cancelled'`, and every listing that counts, shows or sums readings starts from
`club_readings`, which leaves it out. Fetching one by id still finds it, so that cancelling
twice is harmless and an admin is told "cancelled" rather than "no such reading".
"""

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Reading


def club_readings(club_id: int) -> Select[tuple[Reading]]:
    """The club's readings that count: everything but the cancelled ones."""
    return select(Reading).where(Reading.club_id == club_id, Reading.status != "cancelled")


async def get_club_reading(session: AsyncSession, club_id: int, reading_id: int) -> Reading | None:
    """The reading if it is this club's, cancelled or not. Another club's is `None`, exactly
    like one that does not exist."""
    return await session.scalar(
        select(Reading).where(Reading.club_id == club_id, Reading.id == reading_id)
    )
