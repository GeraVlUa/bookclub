"""The member's personal shelf, served under `/api/books`.

Every member may add books she owns or has read, and keep her own rating and finished date.
The shelf is private to the caller inside her club: another member cannot list it, read its
statistics or fetch a cover of a book that exists only on someone else's shelf. The cover route
in `server.api.books` enforces the same scope.

Adding a book creates its `books` row and the caller's `user_books` entry. Editing a personal
book's details is allowed only when no club reading uses the book and she added it; a book
used by a reading has club-owned details. Removing a book from the shelf deletes the book row
too when nothing else references it.
"""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.books import (
    Author,
    CoverUrl,
    ImageFetcher,
    Pages,
    Title,
    get_image_fetcher,
    read_cover,
)
from server.api.deps import current_user
from server.api.routing import BoundedRoute
from server.db.models import Book, Club, User, UserBook
from server.db.session import get_session
from server.db.queries.shelf import (
    ShelfPageData,
    ShelfRow,
    ShelfStatsData,
    list_shelf,
    load_shelf_entry,
    shelf_stats,
    today_in_zone,
)
from server.schemas.book import BookOut
from server.schemas.shelf import ShelfCounts, ShelfItem, ShelfPage, ShelfStatsOut, ShelfStatus

router = APIRouter(tags=["shelf"], route_class=BoundedRoute)

TrimmedTitle = Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=300), Form()]


def _validate_window(from_date: date | None, to_date: date | None) -> None:
    if from_date is not None and to_date is not None and to_date < from_date:
        raise HTTPException(status_code=422, detail="to must not be before from")


def _item(row: ShelfRow, user_id: int) -> ShelfItem:
    book = row.book
    return ShelfItem(
        book=BookOut(
            id=book.id,
            title=book.title,
            author=book.author,
            pages=book.pages,
            has_cover=row.has_cover,
        ),
        status=row.entry.status,
        rating=row.entry.rating,
        finished_on=row.entry.finished_on,
        can_edit=not row.in_reading and book.added_by == user_id,
    )


def _page(data: ShelfPageData, user_id: int, page: int, page_size: int) -> ShelfPage:
    return ShelfPage(
        items=[_item(row, user_id) for row in data.rows],
        total=data.total,
        page=page,
        page_size=page_size,
        counts=ShelfCounts(**data.counts),
        years=data.years,
    )


def _stats(data: ShelfStatsData) -> ShelfStatsOut:
    return ShelfStatsOut(
        books_read=data.books_read,
        pages_read=data.pages_read,
        discussions=data.discussions,
        monthly=data.monthly,
        best_month=data.best_month,
        best_month_count=data.best_month_count,
    )


@router.get("/books", response_model=ShelfPage)
async def books(
    status: ShelfStatus | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 24,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ShelfPage:
    """The caller's own shelf, filtered by status, search and year.

    `from`/`to` apply to `read` entries only (their `finished_on`); books being read or owned
    are current and always shown. `counts` follow the search and year, not the status filter,
    so the three tabs keep their totals while one is open.
    """
    me, club = caller
    _validate_window(from_, to)
    data = await list_shelf(
        session,
        club.id,
        me.id,
        status=status,
        q=q,
        from_date=from_,
        to_date=to,
        page=page,
        page_size=page_size,
    )
    return _page(data, me.id, page, page_size)


@router.get("/books/stats", response_model=ShelfStatsOut)
async def stats(
    from_: Annotated[date, Query(alias="from")],
    to: date,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ShelfStatsOut:
    """The caller's year in numbers: finished books and pages, club discussions she took
    part in, and the busiest month."""
    me, club = caller
    _validate_window(from_, to)
    data = await shelf_stats(session, club, me.id, from_, to)
    return _stats(data)


@router.post("/books", status_code=201, response_model=ShelfItem)
async def add_book(
    title: Title,
    author: Author = None,
    pages: Pages = None,
    status: Annotated[ShelfStatus, Form()] = "own",
    rating: Annotated[int | None, Form(ge=1, le=5)] = None,
    finished_on: Annotated[date | None, Form()] = None,
    cover: Annotated[UploadFile | None, File()] = None,
    cover_url: CoverUrl = None,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    fetch: ImageFetcher = Depends(get_image_fetcher),
) -> ShelfItem:
    me, club = caller
    if status != "read" and (rating is not None or finished_on is not None):
        raise HTTPException(
            status_code=422, detail="rating and finished_on belong to a read book"
        )
    stored = await read_cover(cover, cover_url, fetch)
    if status == "read" and finished_on is None:
        finished_on = today_in_zone(club.timezone)
    book = Book(
        club_id=club.id,
        title=title,
        author=author or None,
        pages=pages,
        added_by=me.id,
    )
    if stored is not None:
        book.cover_bytes, book.cover_mime = stored
    session.add(book)
    await session.flush()
    entry = UserBook(
        club_id=club.id,
        user_id=me.id,
        book_id=book.id,
        status=status,
        rating=rating if status == "read" else None,
        finished_on=finished_on if status == "read" else None,
    )
    session.add(entry)
    await session.commit()
    return ShelfItem(
        book=BookOut(
            id=book.id,
            title=book.title,
            author=book.author,
            pages=book.pages,
            has_cover=stored is not None,
        ),
        status=entry.status,
        rating=entry.rating,
        finished_on=entry.finished_on,
        can_edit=True,
    )


@router.patch("/books/{book_id}", response_model=ShelfItem)
async def edit_book(
    book_id: int,
    title: TrimmedTitle = None,
    author: Author = None,
    clear_author: Annotated[bool, Form()] = False,
    pages: Pages = None,
    clear_pages: Annotated[bool, Form()] = False,
    status: Annotated[ShelfStatus | None, Form()] = None,
    rating: Annotated[int | None, Form(ge=1, le=5)] = None,
    clear_rating: Annotated[bool, Form()] = False,
    finished_on: Annotated[date | None, Form()] = None,
    clear_finished_on: Annotated[bool, Form()] = False,
    cover: Annotated[UploadFile | None, File()] = None,
    cover_url: CoverUrl = None,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    fetch: ImageFetcher = Depends(get_image_fetcher),
) -> ShelfItem:
    """Change one of the caller's shelf entries.

    Omitted fields stay as they are. Clearing a nullable field (`author`, `pages`, `rating`,
    `finished_on`) has its own `clear_*` flag, because an empty form field is indistinguishable
    from an omitted one. Book details can be edited only while the book is not used by a club
    reading and the caller added it; the shelf fields are always hers to change.
    """
    me, club = caller
    row = await load_shelf_entry(session, club.id, me.id, book_id)
    if row is None:
        raise HTTPException(status_code=404, detail="no such book on your shelf")
    if author is not None and clear_author:
        raise HTTPException(status_code=422, detail="give author or clear_author, not both")
    if pages is not None and clear_pages:
        raise HTTPException(status_code=422, detail="give pages or clear_pages, not both")
    if rating is not None and clear_rating:
        raise HTTPException(status_code=422, detail="give rating or clear_rating, not both")
    if finished_on is not None and clear_finished_on:
        raise HTTPException(
            status_code=422, detail="give finished_on or clear_finished_on, not both"
        )

    has_book_changes = any(
        (
            title is not None,
            author is not None,
            clear_author,
            pages is not None,
            clear_pages,
            cover is not None,
            bool(cover_url),
        )
    )
    can_edit = not row.in_reading and row.book.added_by == me.id
    if has_book_changes and not can_edit:
        raise HTTPException(
            status_code=403, detail="a book's details belong to the club once it is in a reading"
        )
    stored = await read_cover(cover, cover_url, fetch)

    effective_status = status if status is not None else row.entry.status
    if effective_status != "read" and (rating is not None or finished_on is not None):
        raise HTTPException(
            status_code=422, detail="rating and finished_on belong to a read book"
        )

    if has_book_changes:
        if title is not None:
            row.book.title = title
        if author is not None:
            row.book.author = author
        elif clear_author:
            row.book.author = None
        if pages is not None:
            row.book.pages = pages
        elif clear_pages:
            row.book.pages = None
        if stored is not None:
            row.book.cover_bytes, row.book.cover_mime = stored

    entry = row.entry
    if status is not None and status != entry.status:
        entry.status = status
        if status != "read":
            entry.rating = None
            entry.finished_on = None
        else:
            # Becoming read without a date means today on the club's clock.
            if finished_on is None and not clear_finished_on:
                entry.finished_on = today_in_zone(club.timezone)
    if clear_rating:
        entry.rating = None
    elif rating is not None:
        entry.rating = rating
    if clear_finished_on:
        entry.finished_on = None
    elif finished_on is not None:
        entry.finished_on = finished_on

    await session.commit()
    has_cover = row.book.cover_mime is not None
    return ShelfItem(
        book=BookOut(
            id=row.book.id,
            title=row.book.title,
            author=row.book.author,
            pages=row.book.pages,
            has_cover=has_cover,
        ),
        status=entry.status,
        rating=entry.rating,
        finished_on=entry.finished_on,
        can_edit=not row.in_reading and row.book.added_by == me.id,
    )


@router.delete("/books/{book_id}", status_code=204)
async def remove_book(
    book_id: int,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    me, club = caller
    row = await load_shelf_entry(session, club.id, me.id, book_id)
    if row is None:
        raise HTTPException(status_code=404, detail="no such book on your shelf")
    await session.delete(row.entry)
    await session.flush()
    if not row.in_reading:
        remaining = await session.scalar(
            select(func.count())
            .select_from(UserBook)
            .where(UserBook.club_id == club.id, UserBook.book_id == book_id)
        )
        if not remaining:
            await session.delete(row.book)
    await session.commit()
    return Response(status_code=204)
