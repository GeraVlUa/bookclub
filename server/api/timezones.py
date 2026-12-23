"""GET /api/timezones: the supported time zone dictionary.

Public on purpose: the club-creation form runs before a session exists, and the values are
static reference data, not anyone's data.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.queries.settings import list_timezones
from server.db.session import get_session

router = APIRouter(tags=["timezones"])


@router.get("/timezones", response_model=list[str])
async def get_timezones(session: AsyncSession = Depends(get_session)) -> list[str]:
    return await list_timezones(session)
