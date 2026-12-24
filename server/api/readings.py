"""Member-facing writes on one reading: joining it, and recording progress in it.

POST /api/readings/{id}/join: every member's first act in the product.

Joining is for every member, so the caller is `current_user` and nothing else: no admin check
and no Telegram call. The join itself lives in
`server.db.queries.readings`, because stage 4's "Читаю" button in the group chat does the same
thing and must not copy its rules.

A finished or cancelled reading is refused (409); joining one already joined is a 200 with the
same row. Nothing stops her joining several readings at once: the club runs two books in
parallel and a member may read both.

POST /api/readings/{id}/progress: the thing members do most. She types a page (or a percentage);
the server stores the position as a percentage, appends a row to her log and answers with the
position and the page it reads back as. Same line as joining: a finished or cancelled reading is
409 (a closed round is not edited), and so is one she has not joined (joining is its own act, never
a side effect). A page for a book with no page count is 400 (a body of its own shape, unlike the 422 of request
validation); minutes are not offered at all. The request path is pure database work.

POST /api/readings/{id}/finish: she closes her own book, with a rating of 1 to 5 or without one.
It is her participation that finishes, not the reading (the round's status is the admin's). A
cancelled round is refused (409), a closed one is not: the club rates after the discussion. Not
having joined is 409. Finishing again is a 200 that changes the rating and puts a position that
slipped back to 100 again.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user, require_permission
from server.auth.permissions import READINGS_MANAGE
from server.api.routing import BoundedRoute
from server.db.models import Book, Club, Reading, User
from server.db.queries.progress import (
    NotJoined,
    ReadingClosed,
    finish_participation,
    record_progress,
)
from server.db.queries.readings import (
    ReadingNotFound,
    ReadingNotJoinable,
    get_club_reading,
    join_reading,
)
from server.db.session import get_session
from server.progress import UnknownBookLength, to_page
from server.schemas.error import ErrorOut
from server.schemas.participation import FinishIn, ParticipationOut
from server.schemas.progress import ProgressIn, ProgressOut
from server.schemas.reading import ReadingIn, ReadingOut, ReadingPatch

router = APIRouter(tags=["reading"])
admin_router = APIRouter(prefix="/admin", tags=["admin"], route_class=BoundedRoute)


@router.post(
    "/readings/{reading_id}/join",
    status_code=201,
    response_model=ParticipationOut,
    responses={
        200: {"model": ParticipationOut, "description": "She had already joined."},
        404: {"model": ErrorOut, "description": "No such reading in her club."},
        409: {"model": ErrorOut, "description": "The reading is finished or cancelled."},
    },
)
async def join(
    reading_id: int,
    response: Response,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ParticipationOut:
    me, club = caller
    try:
        joined = await join_reading(session, me, club.id, reading_id)
    except ReadingNotFound:
        raise HTTPException(status_code=404, detail="no such reading") from None
    except ReadingNotJoinable as refusal:
        raise HTTPException(
            status_code=409, detail=f"a {refusal.status} reading cannot be joined"
        ) from None
    await session.commit()
    if not joined.created:
        response.status_code = 200
    return ParticipationOut.model_validate(joined.participation)


@router.post(
    "/readings/{reading_id}/progress",
    status_code=201,
    response_model=ProgressOut,
    responses={
        400: {"model": ErrorOut, "description": "This book cannot take that unit (no page count)."},
        404: {"model": ErrorOut, "description": "No such reading in her club."},
        409: {"model": ErrorOut, "description": "The reading is closed, or she has not joined it."},
    },
)
async def record(
    reading_id: int,
    body: ProgressIn,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ProgressOut:
    me, club = caller
    try:
        recorded = await record_progress(session, me, club.id, reading_id, body.value, body.unit)
    except ReadingNotFound:
        raise HTTPException(status_code=404, detail="no such reading") from None
    except ReadingClosed as refusal:
        raise HTTPException(
            status_code=409, detail=f"a {refusal.status} reading takes no progress"
        ) from None
    except NotJoined:
        raise HTTPException(
            status_code=409, detail="you have not joined this reading: join it first"
        ) from None
    except UnknownBookLength as refusal:
        raise HTTPException(status_code=400, detail=str(refusal)) from None
    await session.commit()
    pct = recorded.progress.pct
    return ProgressOut(pct=pct, page=to_page(pct, recorded.book))


@router.post(
    "/readings/{reading_id}/finish",
    response_model=ParticipationOut,
    responses={
        404: {"model": ErrorOut, "description": "No such reading in her club."},
        409: {"model": ErrorOut, "description": "The reading is cancelled, or she has not joined it."},
    },
)
async def finish(
    reading_id: int,
    body: FinishIn,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> ParticipationOut:
    me, club = caller
    try:
        finished = await finish_participation(session, me, club.id, reading_id, body.rating)
    except ReadingNotFound:
        raise HTTPException(status_code=404, detail="no such reading") from None
    except ReadingClosed as refusal:
        raise HTTPException(
            status_code=409, detail=f"a {refusal.status} reading cannot be finished"
        ) from None
    except NotJoined:
        raise HTTPException(
            status_code=409, detail="you have not joined this reading: join it first"
        ) from None
    await session.commit()
    return ParticipationOut.model_validate(finished)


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


@admin_router.post("/readings", status_code=201, response_model=ReadingOut)
async def create_reading(
        body: ReadingIn,
        caller: tuple[User, Club] = Depends(require_permission(READINGS_MANAGE)),
        session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    user, club = caller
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
        created_by=user.id,
    )
    session.add(reading)
    await session.commit()
    return _out(reading)


@admin_router.patch("/readings/{reading_id}", response_model=ReadingOut)
async def update_reading(
        reading_id: int,
        body: ReadingPatch,
        caller: tuple[User, Club] = Depends(require_permission(READINGS_MANAGE)),
        session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    _user, club = caller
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


@admin_router.delete("/readings/{reading_id}", response_model=ReadingOut)
async def cancel_reading(
        reading_id: int,
        caller: tuple[User, Club] = Depends(require_permission(READINGS_MANAGE)),
        session: AsyncSession = Depends(get_session),
) -> ReadingOut:
    """Cancelling is not deleting: the row, and whatever hangs off it, stays."""
    _user, club = caller
    reading = await get_club_reading(session, club.id, reading_id)
    if reading is None:
        raise HTTPException(status_code=404, detail="no such reading")
    if reading.status == "finished":
        raise HTTPException(status_code=409, detail="a finished reading is history; it cannot be cancelled")
    reading.status = "cancelled"
    await session.commit()
    return _out(reading)


router.include_router(admin_router)
