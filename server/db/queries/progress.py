"""Progress is an append-only log; a participation's current position is its latest row."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Book, Member, Participation, Progress, Reading
from server.db.queries.readings import ReadingNotFound
from server.progress import to_pct

# A round that is ahead or under way takes progress (she may have started early); a finished one
# is history and a cancelled one is not read. Today the same line as joining (`JOINABLE_STATUSES`
# in `server.db.queries.readings`: a closed round is not edited), but its own tuple: a change to
# who may join must not silently change who may record, or the other way round.
RECORDABLE_STATUSES = ("planned", "active")


class ReadingClosed(Exception):
    """The reading exists and she is in it, but it is finished or cancelled."""

    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


class NotJoined(Exception):
    """She has not joined this reading. Joining is its own act, never a side effect of progress."""


@dataclass(frozen=True)
class Recorded:
    progress: Progress
    book: Book


async def record_progress(
    session: AsyncSession,
    member: Member,
    reading_id: int,
    value: Decimal,
    unit: Literal["page", "percent", "minutes"],
) -> Recorded:
    """Append one row to `member`'s progress log in the reading; never update an earlier one.

    The club is the member's own, never a parameter. Raises `ReadingNotFound` (another club's
    reading, or one whose book is another club's, is exactly that), `ReadingClosed`, `NotJoined`,
    and `server.progress.UnknownBookLength` (from the conversion, after the checks above, so a
    refusal never depends on the book). The caller commits.

    The new row is the current position: `created_at` is the transaction's `now()` and the
    ordering of `current_positions_by_reading` breaks a tie, such as two entries in one
    transaction, on `id`. Going backwards is simply the next row.

    Left deliberately unguarded, as in `join_reading`: a reading cancelled or finished in the
    instant between the status check and the insert still takes the row.
    """
    found = (
        await session.execute(
            select(Reading, Book)
            .join(Book, Book.id == Reading.book_id)
            .where(
                Reading.id == reading_id,
                Reading.club_id == member.club_id,
                Book.club_id == member.club_id,
            )
        )
    ).first()
    if found is None:
        raise ReadingNotFound(reading_id)
    reading, book = found
    if reading.status not in RECORDABLE_STATUSES:
        raise ReadingClosed(reading.status)
    participation_id = await session.scalar(
        select(Participation.id).where(
            Participation.club_id == member.club_id,
            Participation.reading_id == reading.id,
            Participation.member_id == member.id,
        )
    )
    if participation_id is None:
        raise NotJoined(reading.id)
    row = Progress(
        club_id=member.club_id,
        participation_id=participation_id,
        pct=to_pct(value, unit, book),
        raw_value=value,
        raw_unit=unit,
    )
    session.add(row)
    await session.flush()
    return Recorded(row, book)


async def current_positions_by_reading(
    session: AsyncSession, club_id: int, reading_ids: list[int]
) -> dict[int, dict[int, Decimal]]:
    """`{reading_id: {member_id: latest pct}}` for several readings in one query.

    `DISTINCT ON (participation_id)` with the newest first keeps one row per participation; `id`
    breaks the tie between rows written in one transaction (they share `created_at`). A
    participation with no rows is absent. Scoped to the club on both tables.
    """
    if not reading_ids:
        return {}
    latest = (
        select(Progress.participation_id, Progress.pct)
        .where(Progress.club_id == club_id)
        .ext(distinct_on(Progress.participation_id))
        .order_by(Progress.participation_id, Progress.created_at.desc(), Progress.id.desc())
        .subquery()
    )
    rows = await session.execute(
        select(Participation.reading_id, Participation.member_id, latest.c.pct)
        .join(latest, latest.c.participation_id == Participation.id)
        .where(Participation.club_id == club_id, Participation.reading_id.in_(reading_ids))
    )
    positions: dict[int, dict[int, Decimal]] = {rid: {} for rid in reading_ids}
    for reading_id, member_id, pct in rows:
        positions[reading_id][member_id] = pct
    return positions


async def participants(
    session: AsyncSession, club_id: int, reading_ids: list[int]
) -> list[tuple[int, Member]]:
    """`(reading_id, member)` for everyone who joined one of the readings, in join order."""
    if not reading_ids:
        return []
    rows = await session.execute(
        select(Participation.reading_id, Member)
        .join(Member, Member.id == Participation.member_id)
        .where(
            Participation.club_id == club_id,
            Member.club_id == club_id,
            Participation.reading_id.in_(reading_ids),
        )
        .order_by(Participation.joined_at, Participation.id)
    )
    return [(reading_id, member) for reading_id, member in rows]
