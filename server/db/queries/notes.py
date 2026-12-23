"""Notes: access by book, spoiler filtering, anchors, editing and the Thoughts contexts.

Notes belong to `(user_id, book_id)`. Visibility is decided here, on the server: a query only
ever selects notes the caller may see, and a separate query counts only the public notes that
are still ahead of her progress for the spoiler placeholder. Hidden note bodies never leave
this module.

The current club decides which book contexts she can open (a shelf entry or a joined reading
there). Once she has access, notes for the same `book_id` are shared across clubs and
readings; `club_id` on a note is only its origin.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from server.db.models import (
    Book,
    Club,
    Note,
    Participation,
    Progress,
    Reading,
    User,
    UserBook,
)
from server.db.queries.settings import display_name_overrides
from server.progress import UnknownBookLength, to_pct

NoteScope = Literal["mine", "all"]


class InvalidNoteAnchor(Exception):
    """The anchor value is valid for its unit but not for this book (e.g. page 500 of 300)."""


@dataclass(frozen=True)
class NoteRow:
    note: Note
    author: User
    display_name: str


@dataclass(frozen=True)
class LockedData:
    count: int
    from_pct: Decimal | None
    to_pct: Decimal | None


@dataclass(frozen=True)
class ContextReading:
    reading: Reading
    book: Book
    has_cover: bool


@dataclass(frozen=True)
class ContextShelf:
    book: Book
    status: str
    has_cover: bool


@dataclass(frozen=True)
class ContextsData:
    current: list[ContextReading]
    shelf: list[ContextShelf]
    history: list[ContextReading]


def validate_anchor(book: Book, unit: str, value: Decimal) -> Decimal:
    """Canonical `pct` for a page/percent anchor, refusing a page the book does not have."""
    if unit == "page":
        if not book.pages:
            raise UnknownBookLength(
                "this book has no page count: anchor the thought by percentage instead"
            )
        if value != value.to_integral_value():
            raise InvalidNoteAnchor("page must be a whole number")
        if value < 1 or value > book.pages:
            raise InvalidNoteAnchor(f"page must be between 1 and {book.pages}")
    elif unit == "percent":
        if value < 0 or value > 100:
            raise InvalidNoteAnchor("percent must be between 0 and 100")
    else:  # pragma: no cover - Pydantic already narrows the unit
        raise InvalidNoteAnchor(f"unknown anchor unit: {unit}")
    return to_pct(value, unit, book)  # type: ignore[arg-type]


async def load_note_book(
    session: AsyncSession, user_id: int, club_id: int, book_id: int
) -> Book | None:
    """The book if this member can open it in this club: on her shelf or in a reading she
    joined (a cancelled reading does not count). Another club's shelf is not accessible."""
    shelf = exists().where(
        UserBook.club_id == club_id,
        UserBook.user_id == user_id,
        UserBook.book_id == Book.id,
    )
    joined = exists().where(
        Participation.club_id == club_id,
        Participation.user_id == user_id,
        Participation.reading_id == Reading.id,
        Reading.club_id == club_id,
        Reading.book_id == Book.id,
        Reading.status != "cancelled",
    )
    return await session.scalar(
        select(Book).where(Book.id == book_id, or_(shelf, joined))
    )


async def has_book_participation(
    session: AsyncSession, user_id: int, book_id: int
) -> bool:
    """Whether she joined any non-cancelled reading of this book, in any club."""
    found = await session.scalar(
        select(
            exists().where(
                Participation.user_id == user_id,
                Participation.club_id == Reading.club_id,
                Participation.reading_id == Reading.id,
                Reading.book_id == book_id,
                Reading.status != "cancelled",
            )
        )
    )
    return bool(found)


async def effective_progress(
    session: AsyncSession, user_id: int, book_id: int
) -> Decimal:
    """Her progress in the book for the spoiler rule: the max of the latest positions in all
    her readings of it, 100 once she finished one, and 100 when it is marked read on a shelf."""
    finished = await session.scalar(
        select(
            exists().where(
                Participation.user_id == user_id,
                Participation.club_id == Reading.club_id,
                Participation.reading_id == Reading.id,
                Reading.book_id == book_id,
                Reading.status != "cancelled",
                Participation.finished_at.is_not(None),
            )
        )
    )
    if finished:
        return Decimal("100.00")
    ranked = (
        select(
            Progress.pct.label("pct"),
            func.row_number()
            .over(
                partition_by=Progress.participation_id,
                order_by=(Progress.created_at.desc(), Progress.id.desc()),
            )
            .label("rank"),
        )
        .join(Participation, Participation.id == Progress.participation_id)
        .join(Reading, Reading.id == Participation.reading_id)
        .where(
            Progress.club_id == Participation.club_id,
            Participation.user_id == user_id,
            Participation.club_id == Reading.club_id,
            Reading.book_id == book_id,
            Reading.status != "cancelled",
        )
        .subquery()
    )
    rows = (
        await session.execute(select(ranked.c.pct).where(ranked.c.rank == 1))
    ).scalars().all()
    best = Decimal("0.00")
    for pct in rows:
        if pct > best:
            best = pct
    read_on_shelf = await session.scalar(
        select(
            exists().where(
                UserBook.user_id == user_id,
                UserBook.book_id == book_id,
                UserBook.status == "read",
            )
        )
    )
    return Decimal("100.00") if read_on_shelf else best


async def list_visible_notes(
    session: AsyncSession,
    me_id: int,
    book: Book,
    scope: NoteScope,
) -> list[NoteRow]:
    """Notes this caller may see, ordered by position in the book then creation.

    `mine` returns only her own notes. `all` adds other members' public notes she has reached;
    without a joined reading of the book there are no others' notes in her view.
    """
    if scope == "mine" or not await has_book_participation(session, me_id, book.id):
        condition = Note.user_id == me_id
    else:
        progress = await effective_progress(session, me_id, book.id)
        reached = and_(
            Note.user_id != me_id,
            Note.is_private.is_(False),
            Note.pct <= progress,
        )
        condition = or_(Note.user_id == me_id, reached)

    rows = (
        await session.execute(
            select(Note, User)
            .join(User, User.id == Note.user_id)
            .where(Note.book_id == book.id, condition)
            .order_by(Note.pct.asc(), Note.created_at.asc(), Note.id.asc())
        )
    ).all()
    names = await display_name_overrides(session, list({user.id for _note, user in rows}))
    return [
        NoteRow(note, author, names.get(author.id, author.first_name))
        for note, author in rows
    ]


async def locked_summary(
    session: AsyncSession, me_id: int, book: Book
) -> LockedData:
    """Count and position range of other people's public notes ahead of her progress.

    No joined reading means nothing to unlock, so the answer is empty rather than leaking that
    other members wrote about a book she only keeps on her shelf. Private notes are never
    counted.
    """
    if not await has_book_participation(session, me_id, book.id):
        return LockedData(0, None, None)
    progress = await effective_progress(session, me_id, book.id)
    count, from_pct, to_pct = (
        await session.execute(
            select(func.count(), func.min(Note.pct), func.max(Note.pct)).where(
                Note.book_id == book.id,
                Note.user_id != me_id,
                Note.is_private.is_(False),
                Note.pct > progress,
            )
        )
    ).one()
    return LockedData(int(count), from_pct, to_pct)


async def has_visible_note(
    session: AsyncSession, me_id: int, book: Book
) -> bool:
    """Whether any thought on this book is visible to her: her own, or others' public ones
    she has reached after joining a reading. Used to keep history to books with thoughts."""
    if not await has_book_participation(session, me_id, book.id):
        condition = Note.user_id == me_id
    else:
        progress = await effective_progress(session, me_id, book.id)
        condition = or_(
            Note.user_id == me_id,
            and_(Note.is_private.is_(False), Note.pct <= progress),
        )
    found = await session.scalar(
        select(exists().where(Note.book_id == book.id, condition))
    )
    return bool(found)


async def create_note(
    session: AsyncSession,
    member: User,
    club_id: int,
    book: Book,
    *,
    unit: Literal["page", "percent"],
    value: Decimal,
    body: str,
    is_private: bool,
) -> Note:
    value = value.quantize(Decimal("0.01"))
    note = Note(
        club_id=club_id,
        user_id=member.id,
        book_id=book.id,
        pct=validate_anchor(book, unit, value),
        raw_value=value,
        raw_unit=unit,
        body=body,
        is_private=is_private,
    )
    session.add(note)
    await session.flush()
    return note


async def load_own_note(
    session: AsyncSession, me_id: int, club_id: int, note_id: int
) -> tuple[Note, Book] | None:
    """Her note and its book, when the book is accessible in this club. Someone else's note
    is indistinguishable from one that does not exist."""
    note = await session.scalar(
        select(Note).where(Note.id == note_id, Note.user_id == me_id)
    )
    if note is None:
        return None
    book = await load_note_book(session, me_id, club_id, note.book_id)
    if book is None:
        return None
    return note, book


async def edit_note(
    session: AsyncSession,
    note: Note,
    book: Book,
    *,
    body: str | None = None,
    is_private: bool | None = None,
    unit: Literal["page", "percent"] | None = None,
    value: Decimal | None = None,
) -> Note:
    if body is not None:
        note.body = body
    if is_private is not None:
        note.is_private = is_private
    if unit is not None and value is not None:
        value = value.quantize(Decimal("0.01"))
        note.pct = validate_anchor(book, unit, value)
        note.raw_unit = unit
        note.raw_value = value
    await session.flush()
    return note


def _reading_order() -> tuple:
    return (Reading.starts_on, Reading.id)


async def note_contexts(
    session: AsyncSession, user_id: int, club_id: int
) -> ContextsData:
    """Books for the Thoughts tab: current joined readings, the shelf, and finished history."""
    current_rows = (
        await session.execute(
            select(Reading, Book, Book.cover_bytes.is_not(None))
            .join(
                Participation,
                and_(
                    Participation.reading_id == Reading.id,
                    Participation.club_id == Reading.club_id,
                ),
            )
            .join(Book, Book.id == Reading.book_id)
            .where(
                Reading.club_id == club_id,
                Participation.club_id == club_id,
                Participation.user_id == user_id,
                Reading.status.in_(("planned", "active")),
            )
            .options(defer(Book.cover_bytes))
            .order_by(
                case((Reading.status == "active", 0), else_=1),
                Reading.starts_on,
                Reading.id,
            )
        )
    ).all()

    history_rows = (
        await session.execute(
            select(Reading, Book, Book.cover_bytes.is_not(None))
            .join(
                Participation,
                and_(
                    Participation.reading_id == Reading.id,
                    Participation.club_id == Reading.club_id,
                ),
            )
            .join(Book, Book.id == Reading.book_id)
            .where(
                Reading.club_id == club_id,
                Participation.club_id == club_id,
                Participation.user_id == user_id,
                Reading.status == "finished",
            )
            .options(defer(Book.cover_bytes))
            .order_by(Reading.ends_on.desc().nullslast(), Reading.id.desc())
        )
    ).all()

    shelf_rows = (
        await session.execute(
            select(UserBook, Book, Book.cover_bytes.is_not(None))
            .join(Book, Book.id == UserBook.book_id)
            .where(UserBook.club_id == club_id, UserBook.user_id == user_id)
            .options(defer(Book.cover_bytes))
            .order_by(UserBook.updated_at.desc(), UserBook.book_id)
        )
    ).all()

    def unique_readings(rows) -> list[ContextReading]:
        seen: set[int] = set()
        result: list[ContextReading] = []
        for reading, book, has_cover in rows:
            if book.id in seen:
                continue
            seen.add(book.id)
            result.append(ContextReading(reading, book, bool(has_cover)))
        return result

    history = []
    for context in unique_readings(history_rows):
        if await has_visible_note(session, user_id, context.book):
            history.append(context)

    return ContextsData(
        current=unique_readings(current_rows),
        shelf=[
            ContextShelf(book, entry.status, bool(has_cover))
            for entry, book, has_cover in shelf_rows
        ],
        history=history,
    )
