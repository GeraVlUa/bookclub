"""GET /api/covers/{book_id}.

Session-gated and club-scoped. A browser cannot put an Authorization header on an <img>, so the
app fetches the cover with `fetch()` and shows it through an object URL; the price is accepted
because the alternatives are worse (a token in the URL leaks through logs and Referer and gives
every member her own cache key; a cookie is blocked as third-party inside Telegram's web client).
A book of another club answers 404, the same as a book that does not exist.
"""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_member
from server.db.models import Book, Club, Member
from server.db.session import get_session
from server.images import STORED_MIME

router = APIRouter(prefix="/api")

# Private: the answer depends on who asks, so a shared cache must not keep it. An hour, not a year:
# a cover can be replaced under the same URL, and the ETag makes the revalidation a cheap 304.
COVER_CACHE_CONTROL = "private, max-age=3600"


@router.get("/covers/{book_id}")
async def get_cover(
    book_id: int,
    request: Request,
    caller: tuple[Member, Club] = Depends(current_member),
    session: AsyncSession = Depends(get_session),
) -> Response:
    _member, club = caller
    row = (
        await session.execute(
            select(Book.cover_bytes, Book.cover_mime).where(
                Book.id == book_id, Book.club_id == club.id
            )
        )
    ).first()
    if row is None or row.cover_bytes is None or row.cover_mime != STORED_MIME:
        raise HTTPException(status_code=404, detail="no cover")
    etag = f'"{hashlib.sha256(row.cover_bytes).hexdigest()[:32]}"'
    headers = {
        "Cache-Control": COVER_CACHE_CONTROL,
        "ETag": etag,
        "Vary": "Authorization",
        # Stored bytes are an image we encoded; make sure no browser decides otherwise.
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Content-Disposition": "inline",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=row.cover_bytes, media_type=STORED_MIME, headers=headers)
