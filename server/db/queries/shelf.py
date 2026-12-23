"""The member's private shelf: querying it, its statistics, and the sync from club readings.

The shelf is `user_books`: a relation between one member, one club and one `books` row. Every
query here is scoped by `club_id` and `user_id` from the caller's session, never from the
request body.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, exists, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from server.db.models import Book, Club, Participation, Reading, UserBook

ShelfStatus = Literal["read", "reading", "own"]


def _zone(name: str | None) -> timezone | ZoneInfo:
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            pass
    return timezone.utc


def today_in_zone(name: str | None) -> date:
    """Today on the club's clock: the day a just-finished book counts as."""
    return datetime.now(_zone(name)).date()


def date_in_zone(instant: datetime, name: str | None) -> date:
    return instant.astimezone(_zone(name)).date()


def _escape_like(term: str) -> str:
    # `%`, `_` and the escape character itself are literal in a title, not wildcards.
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_condition(q: str | None):
    term = (q or "").strip()
    if not term:
        return None
    pattern = f"%{_escape_like(term)}%"
    return or_(
        Book.title.ilike(pattern, escape="\\"),
        Book.author.ilike(pattern, escape="\\"),
    )


@dataclass(frozen=True)
class ShelfRow:
    entry: UserBook
    book: Book
    has_cover: bool
    # Whether a club reading already uses this book; its details then belong to the club, not
    # to just one shelf entry.
    in_reading: bool


@dataclass(frozen=True)
class ShelfPageData:
    rows: list[ShelfRow]
    total: int
    counts: dict[str, int]
    # Years in which the caller finished at least one book, newest first.
    years: list[int]


@dataclass(frozen=True)
class ShelfStatsData:
    books_read: int
    pages_read: int
    discussions: int
    monthly: list[int]
    best_month: int | None
    best_month_count: int


def _read_conditions(from_date: date | None, to_date: date | None):
    conditions = []
    if from_date is not None:
        conditions.append(UserBook.finished_on >= from_date)
    if to_date is not None:
        conditions.append(UserBook.finished_on <= to_date)
    return conditions


def _status_condition(
    status: ShelfStatus | None, from_date: date | None, to_date: date | None
):
    """What the list shows for one status. The year window applies only to `read`; books
    being read or owned are current, whatever year is selected."""
    read_cond = _read_conditions(from_date, to_date)
    if status == "read":
        return and_(UserBook.status == "read", *read_cond)
    if status in ("reading", "own"):
        return UserBook.status == status
    if read_cond:
        return or_(UserBook.status != "read", and_(UserBook.status == "read", *read_cond))
    return true()


async def list_shelf(
    session: AsyncSession,
    club_id: int,
    user_id: int,
    *,
    status: ShelfStatus | None,
    q: str | None,
    from_date: date | None,
    to_date: date | None,
    page: int,
    page_size: int,
) -> ShelfPageData:
    base = (UserBook.club_id == club_id, UserBook.user_id == user_id)
    search = _search_condition(q)
    read_cond = _read_conditions(from_date, to_date)

    counts_stmt = (
        select(
            func.count()
            .filter(and_(UserBook.status == "read", *read_cond))
            .label("read"),
            func.count().filter(UserBook.status == "reading").label("reading"),
            func.count().filter(UserBook.status == "own").label("own"),
        )
        .select_from(UserBook)
        .join(Book, and_(Book.id == UserBook.book_id, Book.club_id == UserBook.club_id))
        .where(*base)
    )
    if search is not None:
        counts_stmt = counts_stmt.where(search)
    counts_row = (await session.execute(counts_stmt)).one()
    counts = {"read": counts_row.read, "reading": counts_row.reading, "own": counts_row.own}

    if status is None:
        total = sum(counts.values())
    else:
        total = counts[status]

    in_reading = exists().where(
        Reading.club_id == club_id, Reading.book_id == Book.id
    ).correlate(Book)
    query = (
        select(UserBook, Book, Book.cover_bytes.is_not(None), in_reading)
        .join(Book, and_(Book.id == UserBook.book_id, Book.club_id == UserBook.club_id))
        .options(defer(Book.cover_bytes))
        .where(*base, _status_condition(status, from_date, to_date))
    )
    if search is not None:
        query = query.where(search)
    query = query.order_by(
        UserBook.finished_on.desc().nullslast(),
        UserBook.created_at.desc(),
        UserBook.book_id.desc(),
    )
    query = query.limit(page_size).offset((page - 1) * page_size)
    result = await session.execute(query)
    rows = [
        ShelfRow(entry, book, bool(has_cover), bool(in_reading))
        for entry, book, has_cover, in_reading in result.all()
    ]

    year_expr = func.extract("year", UserBook.finished_on)
    years = (
        await session.scalars(
            select(year_expr)
            .where(
                UserBook.club_id == club_id,
                UserBook.user_id == user_id,
                UserBook.status == "read",
                UserBook.finished_on.is_not(None),
            )
            .distinct()
            .order_by(year_expr.desc())
        )
    ).all()
    return ShelfPageData(
        rows=rows,
        total=total,
        counts=counts,
        years=[int(value) for value in years],
    )


async def load_shelf_entry(
    session: AsyncSession, club_id: int, user_id: int, book_id: int
) -> ShelfRow | None:
    in_reading = exists().where(
        Reading.club_id == club_id, Reading.book_id == Book.id
    ).correlate(Book)
    found = (
        await session.execute(
            select(UserBook, Book, Book.cover_bytes.is_not(None), in_reading)
            .join(Book, and_(Book.id == UserBook.book_id, Book.club_id == UserBook.club_id))
            .options(defer(Book.cover_bytes))
            .where(
                UserBook.club_id == club_id,
                UserBook.user_id == user_id,
                UserBook.book_id == book_id,
                Book.club_id == club_id,
            )
        )
    ).first()
    if found is None:
        return None
    entry, book, has_cover, has_reading = found
    return ShelfRow(entry, book, bool(has_cover), bool(has_reading))


async def shelf_stats(
    session: AsyncSession,
    club: Club,
    user_id: int,
    from_date: date,
    to_date: date,
) -> ShelfStatsData:
    rows = (
        await session.execute(
            select(UserBook.finished_on, Book.pages)
            .join(Book, and_(Book.id == UserBook.book_id, Book.club_id == UserBook.club_id))
            .where(
                UserBook.club_id == club.id,
                UserBook.user_id == user_id,
                UserBook.status == "read",
                UserBook.finished_on.is_not(None),
                UserBook.finished_on >= from_date,
                UserBook.finished_on <= to_date,
            )
        )
    ).all()
    monthly = [0] * 12
    pages_read = 0
    for finished_on, pages in rows:
        monthly[finished_on.month - 1] += 1
        pages_read += pages or 0

    reading_rows = (
        await session.execute(
            select(Reading.discussion_at, Reading.ends_on)
            .join(
                Participation,
                and_(
                    Participation.reading_id == Reading.id,
                    Participation.club_id == Reading.club_id,
                ),
            )
            .where(
                Participation.club_id == club.id,
                Participation.user_id == user_id,
                Reading.club_id == club.id,
                Reading.status != "cancelled",
            )
        )
    ).all()
    zone = _zone(club.timezone)
    discussions = 0
    for discussion_at, ends_on in reading_rows:
        if discussion_at is not None:
            day = discussion_at.astimezone(zone).date()
        elif ends_on is not None:
            day = ends_on
        else:
            continue
        if from_date <= day <= to_date:
            discussions += 1

    total = sum(monthly)
    if total:
        best_count = max(monthly)
        best_month = monthly.index(best_count) + 1
    else:
        best_count, best_month = 0, None
    return ShelfStatsData(
        books_read=len(rows),
        pages_read=pages_read,
        discussions=discussions,
        monthly=monthly,
        best_month=best_month,
        best_month_count=best_count,
    )


async def join_shelf_entry(
    session: AsyncSession, club_id: int, user_id: int, book_id: int
) -> None:
    """Sync a club-reading join onto the shelf: the book is now being read. A previously
    finished read of the same book starts a new reading; its finished date and rating are
    cleared until it is finished again."""
    stmt = (
        insert(UserBook)
        .values(club_id=club_id, user_id=user_id, book_id=book_id, status="reading")
        .on_conflict_do_update(
            index_elements=["club_id", "user_id", "book_id"],
            set_={
                "status": "reading",
                "rating": None,
                "finished_on": None,
                "updated_at": func.now(),
            },
        )
    )
    await session.execute(stmt)


async def finish_shelf_entry(
    session: AsyncSession,
    club_id: int,
    user_id: int,
    book_id: int,
    finished_on: date,
    rating: int | None,
) -> None:
    """Sync a finished club-reading participation onto the shelf: read, finished on the club's
    date, with the rating she gave. A missing rating does not erase an earlier one."""
    entry = await session.scalar(
        select(UserBook)
        .where(
            UserBook.club_id == club_id,
            UserBook.user_id == user_id,
            UserBook.book_id == book_id,
        )
        .with_for_update()
    )
    if entry is None:
        session.add(
            UserBook(
                club_id=club_id,
                user_id=user_id,
                book_id=book_id,
                status="read",
                rating=rating,
                finished_on=finished_on,
            )
        )
    else:
        entry.status = "read"
        entry.finished_on = finished_on
        if rating is not None:
            entry.rating = rating
