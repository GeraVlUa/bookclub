"""POST /api/admin/books and PATCH /api/admin/books/{id}: a book and, optionally, its cover.

The cover arrives as a file or as a link, never both, and takes the same road either way: bytes
into `server.images.resize_cover`, which decides what they are. The client's declared type and
filename are not read.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from pydantic import StringConstraints
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.admin import BoundedRoute
from server.api.deps import require_admin
from server.db.models import Book, Club, Member
from server.db.session import get_session
from server.images import (
    MAX_COVER_BYTES,
    InvalidImage,
    RemoteImageError,
    fetch_remote_image,
    resize_cover_async,
)
from server.progress import MAX_BOOK_PAGES
from server.schemas.book import BookOut

router = APIRouter(prefix="/api/admin", route_class=BoundedRoute)

ImageFetcher = Callable[[str], Awaitable[bytes]]

# Stripped before the length check: "   " is not a title.
Trimmed = StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
Title = Annotated[str, Trimmed, Form()]
Author = Annotated[str | None, Form(max_length=300)]
Pages = Annotated[int | None, Form(ge=1, le=MAX_BOOK_PAGES)]
CoverUrl = Annotated[str | None, Form(max_length=2048)]


def get_image_fetcher() -> ImageFetcher:
    """A dependency, so tests can stand in for the network."""
    return fetch_remote_image


async def read_cover(
    cover: UploadFile | None, cover_url: str | None, fetch: ImageFetcher
) -> tuple[bytes, str] | None:
    """The cover to store, already resized, or None when none was sent. 4xx on anything else."""
    if cover is not None and cover_url:
        raise HTTPException(status_code=422, detail="send either a cover file or a cover_url")
    try:
        if cover is not None:
            # One byte past the cap is enough to know it is too big, without reading all of it.
            raw = await cover.read(MAX_COVER_BYTES + 1)
            if len(raw) > MAX_COVER_BYTES:
                raise HTTPException(status_code=413, detail="cover is too large")
        elif cover_url:
            raw = await fetch(cover_url)
        else:
            return None
        return await resize_cover_async(raw)
    except InvalidImage as error:
        raise HTTPException(status_code=422, detail=f"cover rejected: {error}") from None
    except RemoteImageError as error:
        raise HTTPException(status_code=422, detail=f"cover_url rejected: {error}") from None


@router.post("/books", status_code=201, response_model=BookOut)
async def create_book(
    title: Title,
    author: Author = None,
    pages: Pages = None,
    cover: Annotated[UploadFile | None, File()] = None,
    cover_url: CoverUrl = None,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    fetch: ImageFetcher = Depends(get_image_fetcher),
) -> BookOut:
    member, club = caller
    stored = await read_cover(cover, cover_url, fetch)
    book = Book(club_id=club.id, title=title, author=author, pages=pages, added_by=member.id)
    if stored is not None:
        book.cover_bytes, book.cover_mime = stored
    session.add(book)
    await session.commit()
    return BookOut(
        id=book.id, title=book.title, author=book.author, pages=book.pages,
        has_cover=stored is not None,
    )


@router.patch("/books/{book_id}", response_model=BookOut)
async def update_book(
    book_id: int,
    title: Annotated[str | None, Trimmed, Form()] = None,
    author: Author = None,
    pages: Pages = None,
    cover: Annotated[UploadFile | None, File()] = None,
    cover_url: CoverUrl = None,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    fetch: ImageFetcher = Depends(get_image_fetcher),
) -> BookOut:
    _member, club = caller
    book = await session.get(Book, book_id)
    # Another club's book is "not found", exactly like one that does not exist.
    if book is None or book.club_id != club.id:
        raise HTTPException(status_code=404, detail="no such book")
    stored = await read_cover(cover, cover_url, fetch)  # before any change: all or nothing
    if title is not None:
        book.title = title
    if author is not None:
        book.author = author
    if pages is not None:
        book.pages = pages
    if stored is not None:
        book.cover_bytes, book.cover_mime = stored
    await session.commit()
    return BookOut(
        id=book.id, title=book.title, author=book.author, pages=book.pages,
        has_cover=book.cover_bytes is not None,
    )
