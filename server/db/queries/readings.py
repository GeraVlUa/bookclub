"""Readings, always within one club.

A cancelled reading is kept: cancelling is not deleting. It is `status = 'cancelled'`.
`active_club_readings` leaves those out. A history or statistics query must decide deliberately
whether it wants them. Fetching one by id still finds it, so that cancelling twice is harmless
and an admin is told "cancelled" rather than "no such reading".
"""

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from server.db.models import Book, Reading


def active_club_readings(club_id: int) -> Select[tuple[Reading]]:
    """The club's readings except the cancelled ones."""
    return select(Reading).where(Reading.club_id == club_id, Reading.status != "cancelled")


async def get_club_reading(session: AsyncSession, club_id: int, reading_id: int) -> Reading | None:
    """The reading if it is this club's, cancelled or not. Another club's is `None`, exactly
    like one that does not exist."""
    return await session.scalar(
        select(Reading).where(Reading.club_id == club_id, Reading.id == reading_id)
    )


def home_readings(club_id: int) -> Select[tuple[Reading, Book, bool]]:
    """What the home screen lists: the club's planned and active readings, each with its book and
    whether the book has a cover.

    Built on `active_club_readings` for the club scope; its cancelled exclusion is subsumed by the
    `planned`/`active` whitelist here (kept so a change to either cannot readmit cancelled ones
    unnoticed). Finished readings are history and are left out too. The cover bytes are deferred and never loaded: only whether they exist.
    """
    return (
        active_club_readings(club_id)
        .where(Reading.status.in_(("planned", "active")))
        .join(Book, Book.id == Reading.book_id)
        .where(Book.club_id == club_id)
        .add_columns(Book, Book.cover_bytes.is_not(None).label("has_cover"))
        .options(defer(Book.cover_bytes))
        .order_by(Reading.starts_on, Reading.id)
    )
