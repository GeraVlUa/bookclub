"""Thoughts: book-scoped at `(user_id, book_id)`, with server-side spoiler filtering.

A note anchors to a page or a percentage; `pct` is the canonical position the spoiler rule
compares against, while `raw_value`/`raw_unit` keep what she typed. Visibility is decided in
`server.db.queries.notes`: responses only ever carry notes the caller may see, and the locked
endpoint counts hidden public notes without returning their text, authors or ids.

The current club decides which books she can open (a joined reading there or a shelf entry).
Once a book is open, its notes follow the book id across clubs; `club_id` on a note is only
where it was written.
"""

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user
from server.db.models import Book, Club, Note, Reading, User
from server.db.queries.notes import (
    ContextsData,
    InvalidNoteAnchor,
    NoteRow,
    create_note,
    edit_note,
    list_visible_notes,
    load_note_book,
    load_own_note,
    locked_summary,
    note_contexts,
)
from server.db.queries.users import get_provider_for_user
from server.db.session import get_session
from server.progress import UnknownBookLength, to_page
from server.schemas.book import BookOut
from server.schemas.note import (
    CurrentNoteContext,
    LockedNotesOut,
    NoteAnchorOut,
    NoteAuthorOut,
    NoteCreate,
    NoteOut,
    NotePatch,
    NotesContextsOut,
    NotesOut,
    ShelfNoteContext,
)
from server.schemas.reading import ReadingOut

router = APIRouter(tags=["notes"])


def _book_out(book: Book, has_cover: bool) -> BookOut:
    return BookOut(
        id=book.id,
        title=book.title,
        author=book.author,
        pages=book.pages,
        has_cover=has_cover,
    )


def _reading_out(reading: Reading) -> ReadingOut:
    return ReadingOut(
        id=reading.id,
        book_id=reading.book_id,
        group_label=reading.group_label,
        starts_on=reading.starts_on,
        ends_on=reading.ends_on,
        discussion_at=reading.discussion_at,
        status=reading.status,
        announced=reading.announce_message_id is not None,
    )


def _contexts_out(data: ContextsData) -> NotesContextsOut:
    def current(items):
        return [
            CurrentNoteContext(
                reading=_reading_out(item.reading),
                book=_book_out(item.book, item.has_cover),
            )
            for item in items
        ]

    return NotesContextsOut(
        current=current(data.current),
        shelf=[
            ShelfNoteContext(
                book=_book_out(item.book, item.has_cover), status=item.status
            )
            for item in data.shelf
        ],
        history=current(data.history),
    )


def _note_out(row: NoteRow, me_id: int, book: Book) -> NoteOut:
    note = row.note
    raw_page = (
        int(note.raw_value)
        if note.raw_unit == "page"
        else to_page(note.pct, book)
    )
    return NoteOut(
        id=note.id,
        author=NoteAuthorOut(
            id=row.author.id,
            first_name=row.author.first_name,
            last_name=row.author.last_name,
            photo_url=row.telegram.photo_url if row.telegram is not None else None,
        ),
        anchor=NoteAnchorOut(
            unit=note.raw_unit,
            value=note.raw_value,
            pct=note.pct,
            page=raw_page,
        ),
        body=note.body,
        is_private=note.is_private,
        is_mine=note.user_id == me_id,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


async def _own_note_out(
    session: AsyncSession, member: User, note: Note, book: Book
) -> NoteOut:
    telegram = await get_provider_for_user(session, member.id, "telegram")
    row = NoteRow(note, member, telegram)
    return _note_out(row, member.id, book)


@router.get("/notes/contexts", response_model=NotesContextsOut)
async def contexts(
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> NotesContextsOut:
    """Books for the Thoughts tab: joined active/planned readings, the shelf, and finished
    readings that have thoughts she can see."""
    me, club = caller
    data = await note_contexts(session, me.id, club.id)
    return _contexts_out(data)


@router.get("/books/{book_id}/notes", response_model=NotesOut)
async def notes(
    book_id: int,
    scope: Literal["mine", "all"] = "mine",
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> NotesOut:
    """Notes this caller may see on the book, ordered by anchor position then creation.

    `scope=mine` is the default and returns only her own thoughts (private ones included).
    `scope=all` adds other members' public notes she has reached: at or behind her effective
    progress in any reading of the book. Hidden notes never enter this response.
    """
    me, club = caller
    book = await load_note_book(session, me.id, club.id, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="no such book")
    rows = await list_visible_notes(session, me.id, book, scope)
    return NotesOut(items=[_note_out(row, me.id, book) for row in rows])


@router.get("/books/{book_id}/notes/locked", response_model=LockedNotesOut)
async def locked(
    book_id: int,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> LockedNotesOut:
    """How many other members' public thoughts are still ahead of her progress, and the
    approximate pages they span. Never their text, authors or ids."""
    me, club = caller
    book = await load_note_book(session, me.id, club.id, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="no such book")
    data = await locked_summary(session, me.id, book)
    return LockedNotesOut(
        count=data.count,
        from_pct=data.from_pct,
        to_pct=data.to_pct,
        from_page=to_page(data.from_pct, book) if data.from_pct is not None else None,
        to_page=to_page(data.to_pct, book) if data.to_pct is not None else None,
    )


@router.post("/books/{book_id}/notes", status_code=201, response_model=NoteOut)
async def add_note(
    book_id: int,
    body: NoteCreate,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> NoteOut:
    """Write a thought anchored to a page or a percentage on a book she can open."""
    me, club = caller
    book = await load_note_book(session, me.id, club.id, book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="no such book")
    try:
        note = await create_note(
            session,
            me,
            club.id,
            book,
            unit=body.unit,
            value=body.value,
            body=body.body,
            is_private=body.is_private,
        )
    except UnknownBookLength as refusal:
        raise HTTPException(status_code=400, detail=str(refusal)) from None
    except InvalidNoteAnchor as refusal:
        raise HTTPException(status_code=422, detail=str(refusal)) from None
    await session.commit()
    return await _own_note_out(session, me, note, book)


@router.patch("/notes/{note_id}", response_model=NoteOut)
async def change_note(
    note_id: int,
    body: NotePatch,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> NoteOut:
    """Edit her own thought: text, privacy, or its anchor (unit and value together)."""
    me, club = caller
    found = await load_own_note(session, me.id, club.id, note_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such note")
    note, book = found
    if body.body is None and body.is_private is None and body.unit is None:
        raise HTTPException(status_code=422, detail="nothing to change")
    try:
        await edit_note(
            session,
            note,
            book,
            body=body.body,
            is_private=body.is_private,
            unit=body.unit,
            value=body.value,
        )
    except UnknownBookLength as refusal:
        raise HTTPException(status_code=400, detail=str(refusal)) from None
    except InvalidNoteAnchor as refusal:
        raise HTTPException(status_code=422, detail=str(refusal)) from None
    await session.commit()
    await session.refresh(note)
    return await _own_note_out(session, me, note, book)


@router.delete("/notes/{note_id}", status_code=204)
async def remove_note(
    note_id: int,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete her own thought. Someone else's is indistinguishable from one that does not exist."""
    me, club = caller
    found = await load_own_note(session, me.id, club.id, note_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such note")
    note, _book = found
    await session.delete(note)
    await session.commit()
    return Response(status_code=204)
