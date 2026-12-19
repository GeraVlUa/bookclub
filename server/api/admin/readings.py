"""POST /api/admin/readings, PATCH and DELETE /api/admin/readings/{id}.

Every lookup is scoped to the caller's club, so another club's book or reading is "no such
book" / "no such reading", exactly like one that does not exist.

Creating a reading does not announce it: that is stage 4's own endpoint (the announcement is a
photo, and `announce_message_id` must hold that message's id).
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.admin import BoundedRoute
from server.api.deps import require_admin
from server.db.models import Book, Club, Member, Reading
from server.db.queries.readings import get_club_reading
from server.db.session import get_session
from server.schemas.reading import ReadingIn, ReadingOut, ReadingPatch

router = APIRouter(prefix="/api/admin", route_class=BoundedRoute)


def _discussion_instant(local: datetime, club: Club) -> datetime:
    """The instant that `local` (a wall-clock time, no zone) is on the club's own clock.

    Refuses a time that does not exist (the hour a spring-forward skips) and one that exists
    twice (the hour an autumn change repeats) rather than picking an answer: `zoneinfo` would
    pick one without telling anyone (`fold=0`), and for the skipped hour that answer is a
    different wall-clock time an hour later. Nobody schedules a discussion at 03:30 on those
    nights; a person who types it should be told.

    A club zone that `ZoneInfo` cannot load (it was stored badly) is a refusal too, naming the
    zone, rather than a 500 or a silent fallback to UTC that would store the wrong instant.
    Callers that already hold an instant (`discussion_at`) never reach this and are unaffected.
    """
    try:
        zone = ZoneInfo(club.timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise HTTPException(
            status_code=422,
            detail=f"the club's time zone {club.timezone!r} is not a known time zone; "
            "send discussion_at as an instant instead",
        ) from None
    first = local.replace(tzinfo=zone, fold=0)
    second = local.replace(tzinfo=zone, fold=1)
    if first.utcoffset() != second.utcoffset():
        # The offsets differ only around a clock change. Going to UTC and back lands on the
        # same wall time when the hour was repeated, and on a different one when it was skipped.
        round_trip = first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
        if round_trip != local:
            raise HTTPException(
                status_code=422,
                detail=f"discussion_at_local {local.isoformat()} does not exist in {club.timezone} "
                "(the clocks skip that hour)",
            )
        raise HTTPException(
            status_code=422,
            detail=f"discussion_at_local {local.isoformat()} happens twice in {club.timezone} "
            "(the clocks repeat that hour); pick a time outside it or send discussion_at",
        )
    return first.astimezone(timezone.utc)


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
    discussion_at = body.discussion_at
    if body.discussion_at_local is not None:
        discussion_at = _discussion_instant(body.discussion_at_local, club)
    reading = Reading(
        club_id=club.id,
        book_id=book.id,
        group_label=body.group_label,
        starts_on=body.starts_on,
        ends_on=body.ends_on,
        discussion_at=discussion_at,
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
    if "discussion_at_local" in changes:
        # Sent as null it clears the discussion, the same as `discussion_at: null`.
        local = changes.pop("discussion_at_local")
        changes["discussion_at"] = None if local is None else _discussion_instant(local, club)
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
