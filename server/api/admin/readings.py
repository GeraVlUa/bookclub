"""POST /api/admin/readings, PATCH and DELETE /api/admin/readings/{id}.

Every lookup is scoped to the caller's club, so another club's book or reading is "no such
book" / "no such reading", exactly like one that does not exist.

Creating a reading does not announce it: that is stage 4's own endpoint (the announcement is a
photo, and `announce_message_id` must hold that message's id).
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.admin import BoundedRoute
from server.api.deps import require_admin
from server.db.models import Book, Club, Member, Reading
from server.db.queries.readings import get_club_reading
from server.db.session import get_session
from server.schemas.reading import ReadingIn, ReadingOut, ReadingPatch

router = APIRouter(prefix="/api/admin", route_class=BoundedRoute)


def _out(reading: Reading) -> ReadingOut:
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


@router.post("/readings", status_code=201, response_model=ReadingOut)
async def create_reading(
    body: ReadingIn,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    member, club = caller
    book = await session.get(Book, body.book_id)
    if book is None or book.club_id != club.id:
        raise HTTPException(status_code=404, detail="no such book")
    reading = Reading(
        club_id=club.id,
        book_id=book.id,
        group_label=body.group_label,
        starts_on=body.starts_on,
        ends_on=body.ends_on,
        discussion_at=body.discussion_at,
        status=body.status,
        created_by=member.id,
    )
    session.add(reading)
    await session.commit()
    return _out(reading)


@router.patch("/readings/{reading_id}", response_model=ReadingOut)
async def update_reading(
    reading_id: int,
    body: ReadingPatch,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    _member, club = caller
    reading = await get_club_reading(session, club.id, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="no such reading")
    if reading.status == "cancelled":
        raise HTTPException(status_code=409, detail="a cancelled reading cannot be changed")
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    starts_on = changes.get("starts_on", reading.starts_on)
    ends_on = changes.get("ends_on", reading.ends_on)
    if starts_on is not None and ends_on is not None and ends_on < starts_on:
        raise HTTPException(status_code=422, detail="ends_on must not be before starts_on")
    for name, value in changes.items():
        setattr(reading, name, value)
    await session.commit()
    return _out(reading)


@router.delete("/readings/{reading_id}", response_model=ReadingOut)
async def cancel_reading(
    reading_id: int,
    caller: tuple[Member, Club] = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    """Cancelling is not deleting: the row, and whatever hangs off it, stays."""
    _member, club = caller
    reading = await get_club_reading(session, club.id, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="no such reading")
    if reading.status == "finished":
        raise HTTPException(status_code=409, detail="a finished reading is history; it cannot be cancelled")
    reading.status = "cancelled"
    await session.commit()
    return _out(reading)
