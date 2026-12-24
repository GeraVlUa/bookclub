"""Books and their covers.

GET /api/books/{book_id}/cover serves the stored cover image.
POST /api/admin/books and PATCH /api/admin/books/{book_id} create and edit a book and,
optionally, its cover. The cover arrives as a file or as a link, never both, and takes the same
road either way: bytes into `server.images.resize_cover`, which decides what they are. The
client's declared type and filename are not read.
"""

import hashlib
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import StringConstraints
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user, require_permission
from server.auth.permissions import BOOKS_MANAGE
from server.api.routing import BoundedRoute
from server.db.models import Book, Club, Reading, User, UserBook
from server.db.session import get_session
from server.images import (
    MAX_COVER_BYTES,
    STORED_MIME,
    InvalidImage,
    RemoteImageError,
    fetch_remote_image,
    resize_cover_async,
)
from server.progress import MAX_BOOK_PAGES
from server.schemas.book import BookOut

router = APIRouter()

admin_router = APIRouter(prefix="/admin", tags=["admin"], route_class=BoundedRoute)

ImageFetcher = Callable[[str], Awaitable[bytes]]

# Stripped before the length check: "   " is not a title.
Trimmed = StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
Title = Annotated[str, Trimmed, Form()]
Author = Annotated[str | None, Form(max_length=300)]
Pages = Annotated[int | None, Form(ge=1, le=MAX_BOOK_PAGES)]
CoverUrl = Annotated[str | None, Form(max_length=2048)]

# Private: the answer depends on who asks, so a shared cache must not keep it. An hour, not a year:
# a cover can be replaced under the same URL, and the ETag makes the revalidation a cheap 304.
COVER_CACHE_CONTROL = "private, max-age=3600"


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


@router.get("/books/{book_id}/cover", tags=["covers"])
async def get_cover(
    book_id: int,
    request: Request,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Session-gated and club-scoped. A browser cannot put an Authorization header on an <img>,
    so the app fetches the cover with `fetch()` and shows it through an object URL; the price is
    accepted because the alternatives are worse (a token in the URL leaks through logs and
    Referer and gives every member her own cache key; a cookie is blocked as third-party inside
    Telegram's web client). A book of another club answers 404, the same as a book that does not
    exist."""
    user, club = caller
    # A book that exists only on someone else's personal shelf is not visible to other
    # members: it is served only to its adder, to a member who has it on her own shelf, or
    # when a club reading uses it. A club-catalogue book with no shelf rows stays visible.
    row = (
        await session.execute(
            select(Book.cover_bytes, Book.cover_mime)
            .where(Book.id == book_id, Book.club_id == club.id)
            .where(
                or_(
                    Book.added_by == user.id,
                    exists().where(
                        Reading.club_id == club.id, Reading.book_id == Book.id
                    ),
                    exists().where(
                        UserBook.club_id == club.id,
                        UserBook.user_id == user.id,
                        UserBook.book_id == Book.id,
                    ),
                    ~exists().where(
                        UserBook.club_id == club.id, UserBook.book_id == Book.id
                    ),
                )
            )
        )
    ).first()
    if row is None or row.cover_bytes is None or row.cover_mime != STORED_MIME:
        raise HTTPException(status_code=404, detail="no cover")
    etag = f'"{hashlib.sha256(row.cover_bytes).hexdigest()[:32]}"'
    headers = {
        "Cache-Control": COVER_CACHE_CONTROL,
        "ETag": etag,
        "Vary": "Authorization, X-Club-Id",
        # Stored bytes are an image we encoded; make sure no browser decides otherwise.
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Content-Disposition": "inline",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=row.cover_bytes, media_type=STORED_MIME, headers=headers)


@admin_router.post("/books", status_code=201, response_model=BookOut)
async def create_book(
    title: Title,
    author: Author = None,
    pages: Pages = None,
    cover: Annotated[UploadFile | None, File()] = None,
    cover_url: CoverUrl = None,
    caller: tuple[User, Club] = Depends(require_permission(BOOKS_MANAGE)),
    session: AsyncSession = Depends(get_session),
    fetch: ImageFetcher = Depends(get_image_fetcher),
) -> BookOut:
    user, club = caller
    stored = await read_cover(cover, cover_url, fetch)
    book = Book(club_id=club.id, title=title, author=author, pages=pages, added_by=user.id)
    if stored is not None:
        book.cover_bytes, book.cover_mime = stored
    session.add(book)
    await session.commit()
    return BookOut(
        id=book.id, title=book.title, author=book.author, pages=book.pages,
        has_cover=stored is not None,
    )


@admin_router.patch("/books/{book_id}", response_model=BookOut)
async def update_book(
    book_id: int,
    title: Annotated[str | None, Trimmed, Form()] = None,
    author: Author = None,
    pages: Pages = None,
    cover: Annotated[UploadFile | None, File()] = None,
    cover_url: CoverUrl = None,
    caller: tuple[User, Club] = Depends(require_permission(BOOKS_MANAGE)),
    session: AsyncSession = Depends(get_session),
    fetch: ImageFetcher = Depends(get_image_fetcher),
) -> BookOut:
    _user, club = caller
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


router.include_router(admin_router)
