"""POST /api/readings/{id}/join: every member's first act in the product.

Joining is for every member, so the caller is `current_member` and nothing else: no admin check
and no Telegram call beyond the caller's own access check. The join itself lives in
`server.db.queries.readings`, because stage 4's "Читаю" button in the group chat does the same
thing and must not copy its rules.

A finished or cancelled reading is refused (409); joining one already joined is a 200 with the
same row. Nothing stops her joining several readings at once: the club runs two books in
parallel and a member may read both.
"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_member
from server.db.models import Club, Member
from server.db.queries.readings import ReadingNotFound, ReadingNotJoinable, join_reading
from server.db.session import get_session
from server.schemas.participation import ParticipationOut

router = APIRouter(prefix="/api")


@router.post(
    "/readings/{reading_id}/join",
    status_code=201,
    response_model=ParticipationOut,
    responses={200: {"model": ParticipationOut, "description": "She had already joined."}},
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
