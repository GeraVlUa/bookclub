"""Progress is an append-only log; a participation's current position is its latest row."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Book, Club, ClubMember, User, Participation, Progress, Reading
from server.db.queries.readings import ReadingNotFound
from server.db.queries.shelf import date_in_zone, finish_shelf_entry
from server.progress import to_pct

# A round that is ahead or under way takes progress (she may have started early); a finished one
# is history and a cancelled one is not read. Today the same line as joining (`JOINABLE_STATUSES`
# in `server.db.queries.readings`: a closed round is not edited, though `FINISHABLE_STATUSES` below
# is the deliberate exception), but its own tuple: a change to
# who may join must not silently change who may record, or the other way round.
RECORDABLE_STATUSES = ("planned", "active")

# A book can be finished, and rated, in any round that happened: ahead, under way, or closed. The
# club reads, then discusses, then the admin closes the round, and people rate after the
# discussion; only a cancelled round never happened. Its own tuple, not `RECORDABLE_STATUSES`
# (a closed round takes no new pages) and not `JOINABLE_STATUSES` (nobody slips into a closed
# round): a change to one of the three rules must not silently change another.
FINISHABLE_STATUSES = ("planned", "active", "finished")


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
    session: AsyncSession,
    member: User,
    club_id: int,
    reading_id: int,
    statuses: tuple[str, ...],
    *,
    lock: bool = False,
) -> tuple[Reading, Book, Participation]:
    """The member's own participation in a reading whose status is one of `statuses`.

    Scoped to the caller's club (`club_id` comes from her token, never the request body) on the
    reading, its book and the participation, each on its own. Raises `ReadingNotFound` (another
    club's reading, or one whose book is another club's, is exactly that), `ReadingClosed` and
    `NotJoined`, in that order. `lock` takes a row lock on the participation, for a caller that
    reads it and then decides what to write.
    """
    found = (
        await session.execute(
            select(Reading, Book)
            .join(Book, Book.id == Reading.book_id)
            .where(
                Reading.id == reading_id,
                Reading.club_id == club_id,
                Book.club_id == club_id,
            )
        )
    ).first()
    if found is None:
        raise ReadingNotFound(reading_id)
    reading, book = found
    if reading.status not in statuses:
        raise ReadingClosed(reading.status)
    query = select(Participation).where(
        Participation.club_id == club_id,
        Participation.reading_id == reading.id,
        Participation.user_id == member.id,
    )
    if lock:
        # `populate_existing`: a participation already in the session's identity map would be
        # returned as it was loaded, and the lock would then guard values that may be stale.
        query = query.with_for_update().execution_options(populate_existing=True)
    participation = await session.scalar(query)
    if participation is None:
        raise NotJoined(reading.id)
    return reading, book, participation


async def record_progress(
    session: AsyncSession,
    member: User,
    club_id: int,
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
    reading, book, participation = await _open_participation(
        session, member, club_id, reading_id, RECORDABLE_STATUSES
    )
    row = Progress(
        club_id=club_id,
        participation_id=participation.id,
        pct=to_pct(value, unit, book),
        raw_value=value,
        raw_unit=unit,
    )
    session.add(row)
    await session.flush()
    return Recorded(row, book)


async def finish_participation(
    session: AsyncSession,
    member: User,
    club_id: int,
    reading_id: int,
    rating: int | None,
) -> Participation:
    """Close `member`'s own book in the reading: stamp `finished_at`, keep the rating, and append
    a final 100 % row so that her position and her finish agree.

    Finishing is hers alone (it is her participation row, not the reading's status; the admin
    closes the round). Raises `ReadingNotFound`, `ReadingClosed` (only a cancelled round, see
    `FINISHABLE_STATUSES`: a closed round may still be finished and rated) and `NotJoined`. A book
    can be finished from `planned`: she may have read ahead.

    Finishing again is a success. The moment she finished does not move, and `None` never erases
    a rating she gave. The 100 % row is appended whenever her current position is below 100,
    independently of `finished_at`: if she logged an earlier page after finishing, the second tap
    puts her group's view back in line with her shelf. Otherwise no row is written. The
    participation is read `FOR UPDATE`, so a double tap serialises instead of writing two rows.
    The caller commits.

    The end is stored as `percent` 100, never as a page: it is true for a book with no page count
    and for an e-book whose last page is not the paperback's.
    """
    _reading, book, participation = await _open_participation(
        session, member, club_id, reading_id, FINISHABLE_STATUSES, lock=True
    )
    if participation.finished_at is None:
        participation.finished_at = func.now()
    current = await session.scalar(
        select(Progress.pct)
        .where(Progress.club_id == club_id, Progress.participation_id == participation.id)
        .order_by(Progress.created_at.desc(), Progress.id.desc())
        .limit(1)
    )
    if current is None or current < 100:
        session.add(
            Progress(
                club_id=club_id,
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
    club = await session.get(Club, club_id)
    finished_on = date_in_zone(
        participation.finished_at, club.timezone if club is not None else "UTC"
    )
    await finish_shelf_entry(
        session,
        club_id,
        member.id,
        book.id,
        finished_on,
        rating if rating is not None else participation.rating,
    )
    return participation


async def current_positions_by_reading(
    session: AsyncSession, club_id: int, reading_ids: list[int]
) -> dict[int, dict[int, Decimal]]:
    """`{reading_id: {user_id: latest pct}}` for several readings in one query.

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
        select(Participation.reading_id, Participation.user_id, latest.c.pct)
        .join(latest, latest.c.participation_id == Participation.id)
        .where(Participation.club_id == club_id, Participation.reading_id.in_(reading_ids))
    )
    positions: dict[int, dict[int, Decimal]] = {rid: {} for rid in reading_ids}
    for reading_id, user_id, pct in rows:
        positions[reading_id][user_id] = pct
    return positions


async def participants(
    session: AsyncSession, club_id: int, reading_ids: list[int]
) -> list[tuple[int, User]]:
    """`(reading_id, member)` for everyone who joined one of the readings, in join order.

    Scoped through `club_members`: a global user who is not a member of this club (her row can
    exist only if some other club put her in a participation here, which the club stamping
    forbids) is never listed.
    """
    if not reading_ids:
        return []
    rows = await session.execute(
        select(Participation.reading_id, User)
        .join(User, User.id == Participation.user_id)
        .join(
            ClubMember,
            (ClubMember.user_id == User.id) & (ClubMember.club_id == club_id),
        )
        .where(
            Participation.club_id == club_id,
            Participation.reading_id.in_(reading_ids),
        )
        .order_by(Participation.joined_at, Participation.id)
    )
    return [(reading_id, member) for reading_id, member in rows]
