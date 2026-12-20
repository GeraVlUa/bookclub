"""Member-facing writes on one reading: joining it, and recording progress in it.

POST /api/readings/{id}/join: every member's first act in the product.

Joining is for every member, so the caller is `current_member` and nothing else: no admin check
and no Telegram call beyond the caller's own access check. The join itself lives in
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
validation); minutes are not offered at all. The request path asks Telegram only about the
caller.

POST /api/readings/{id}/finish: she closes her own book, with a rating of 1 to 5 or without one.
It is her participation that finishes, not the reading (the round's status is the admin's). A
cancelled round is refused (409), a closed one is not: the club rates after the discussion. Not
having joined is 409. Finishing again is a 200 that changes the rating and puts a position that
slipped back to 100 again.
"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_member
from server.db.models import Club, Member
from server.db.queries.progress import (
    NotJoined,
    ReadingClosed,
    finish_participation,
    record_progress,
)
from server.db.queries.readings import ReadingNotFound, ReadingNotJoinable, join_reading
from server.db.session import get_session
from server.progress import UnknownBookLength, to_page
from server.schemas.error import ErrorOut
from server.schemas.participation import FinishIn, ParticipationOut
from server.schemas.progress import ProgressIn, ProgressOut

router = APIRouter(prefix="/api")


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
    caller: tuple[Member, Club] = Depends(current_member),
    session: AsyncSession = Depends(get_session),
) -> ParticipationOut:
    me, _club = caller
    try:
        joined = await join_reading(session, me, reading_id)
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
    caller: tuple[Member, Club] = Depends(current_member),
    session: AsyncSession = Depends(get_session),
) -> ProgressOut:
    me, _club = caller
    try:
        recorded = await record_progress(session, me, reading_id, body.value, body.unit)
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
    caller: tuple[Member, Club] = Depends(current_member),
    session: AsyncSession = Depends(get_session),
) -> ParticipationOut:
    me, _club = caller
    try:
        finished = await finish_participation(session, me, reading_id, body.rating)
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
