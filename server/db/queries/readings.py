"""Readings, always within one club.

A cancelled reading is kept: cancelling is not deleting. It is `status = 'cancelled'`.
`active_club_readings` leaves those out. A history or statistics query must decide deliberately
whether it wants them. Fetching one by id still finds it, so that cancelling twice is harmless
and an admin is told "cancelled" rather than "no such reading".
"""

from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from server.db.models import Book, User, Participation, Reading
from server.db.queries.shelf import join_shelf_entry

# A reading can be joined while it is ahead or under way. A finished one is history (a member
# does not slip into a closed round) and a cancelled one is not something to read.
# Finishing and rating a book has its own tuple, `FINISHABLE_STATUSES` in `server.db.queries.progress`,
# as does recording progress (`RECORDABLE_STATUSES`).
JOINABLE_STATUSES = ("planned", "active")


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


class ReadingNotFound(Exception):
    """No such reading in the member's club: another club's reading is exactly this."""


class ReadingNotJoinable(Exception):
    """The reading exists but is finished or cancelled."""

    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


@dataclass(frozen=True)
class Joined:
    participation: Participation
    # False when she was already in: joining again is a success that changes nothing.
    created: bool


async def join_reading(
    session: AsyncSession, member: User, club_id: int, reading_id: int
) -> Joined:
    """Put `member` into `reading_id` of `club_id`, once however many times and from however
    many devices.

    The club comes from the caller's own session (the token is club-scoped), never from the
    request body, so she cannot be put into another club's reading. Raises `ReadingNotFound`
    (also for another club's reading) and `ReadingNotJoinable` (finished or cancelled, even if
    she had joined earlier: a closed round is not touched).

    A single `INSERT ... ON CONFLICT DO NOTHING` on the unique `(reading_id, user_id)`: a
    concurrent second insert waits for the first to commit and then does nothing, instead of
    raising an integrity error that would abort the transaction. It returns no row for the one
    that lost, who then reads the winner's committed row. The caller commits.

    Left deliberately unguarded: a reading cancelled or finished in the instant between the
    status check and the insert still gets its participation. It is harmless (the home screen
    lists neither) and closing it would need a row lock on every join.
    """
    reading = await get_club_reading(session, club_id, reading_id)
    if reading is None:
        raise ReadingNotFound(reading_id)
    if reading.status not in JOINABLE_STATUSES:
        raise ReadingNotJoinable(reading.status)
    inserted = await session.scalar(
        insert(Participation)
        .values(club_id=club_id, reading_id=reading.id, user_id=member.id)
        .on_conflict_do_nothing(index_elements=["reading_id", "user_id"])
        .returning(Participation)
    )
    if inserted is not None:
        await join_shelf_entry(session, club_id, member.id, reading.book_id)
        return Joined(inserted, created=True)
    existing = await session.scalar(
        select(Participation).where(
            Participation.club_id == club_id,
            Participation.reading_id == reading.id,
            Participation.user_id == member.id,
        )
    )
    if existing is None:
        # The conflicting row is not hers in this club: only a row stamped with another club_id
        # can collide with the unique key and still be invisible here. Never hand it back.
        raise RuntimeError(
            f"participation of user {member.id} in reading {reading.id} "
            f"conflicts with a row of another club"
        )
    return Joined(existing, created=False)
