"""Progress is an append-only log; a participation's current position is its latest row."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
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


async def _open_participation(
    session: AsyncSession, member: Member, reading_id: int, *, lock: bool = False
) -> tuple[Reading, Book, Participation]:
    """The member's own participation in a reading that is hers to write to.

    Scoped to the member's club on the reading, its book and the participation, each on its own.
    Raises `ReadingNotFound` (another club's reading, or one whose book is another club's, is
    exactly that), `ReadingClosed` and `NotJoined`, in that order. `lock` takes a row lock on the
    participation, for a caller that reads it and then decides what to write.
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
    query = select(Participation).where(
        Participation.club_id == member.club_id,
        Participation.reading_id == reading.id,
        Participation.member_id == member.id,
    )
    participation = await session.scalar(query.with_for_update() if lock else query)
    if participation is None:
        raise NotJoined(reading.id)
    return reading, book, participation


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
    reading, book, participation = await _open_participation(session, member, reading_id)
    row = Progress(
        club_id=member.club_id,
        participation_id=participation.id,
        pct=to_pct(value, unit, book),
        raw_value=value,
        raw_unit=unit,
    )
    session.add(row)
    await session.flush()
    return Recorded(row, book)


async def finish_participation(
    session: AsyncSession, member: Member, reading_id: int, rating: int | None
) -> Participation:
    """Close `member`'s own book in the reading: stamp `finished_at`, keep the rating, and append
    a final 100 % row so that her position and her finish agree.

    Finishing is hers alone (it is her participation row, not the reading's status; the admin
    closes the round) and takes the same refusals as recording, for the same reason: `ReadingNotFound`,
    `ReadingClosed` (a closed round is not edited, so a rating cannot be changed there either) and
    `NotJoined`. A book can be finished from `planned`: she may have read ahead.

    Finishing again is a success that changes only the rating, and only when one is given: the
    moment she finished does not move, no second 100 % row is written, and `None` never erases a
    rating she gave. The participation is read `FOR UPDATE`, so a double tap serialises instead
    of writing two rows. The caller commits.

    The end is stored as `percent` 100, never as a page: it is true for a book with no page count
    and for an e-book whose last page is not the paperback's.
    """
    _reading, _book, participation = await _open_participation(session, member, reading_id, lock=True)
    if participation.finished_at is None:
        participation.finished_at = func.now()
        session.add(
            Progress(
                club_id=member.club_id,
                participation_id=participation.id,
                pct=Decimal("100.00"),
                raw_value=Decimal(100),
                raw_unit="percent",
            )
        )
    if rating is not None:
        participation.rating = rating
    await session.flush()
    # `finished_at` was set to a SQL expression: read the stored instant back.
    await session.refresh(participation)
    return participation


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
