"""Progress is an append-only log; a participation's current position is its latest row."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Member, Participation, Progress


async def current_positions_by_reading(
    session: AsyncSession, club_id: int, reading_ids: list[int]
) -> dict[int, dict[int, Decimal]]:
    """`{reading_id: {member_id: latest pct}}` for several readings in one query.

    `DISTINCT ON (participation_id)` with the newest first keeps one row per participation; `id`
    breaks the tie between rows written in one transaction (they share `created_at`). A
    participation with no rows is absent. Scoped to the club on both tables.
    """
    if not reading_ids:
        return {}
    latest = (
        select(Progress.participation_id, Progress.pct)
        .where(Progress.club_id == club_id)
        .ext(distinct_on(Progress.participation_id))
        .order_by(Progress.participation_id, Progress.created_at.desc(), Progress.id.desc())
        .subquery()
    )
    rows = await session.execute(
        select(Participation.reading_id, Participation.member_id, latest.c.pct)
        .join(latest, latest.c.participation_id == Participation.id)
        .where(Participation.club_id == club_id, Participation.reading_id.in_(reading_ids))
    )
    positions: dict[int, dict[int, Decimal]] = {rid: {} for rid in reading_ids}
    for reading_id, member_id, pct in rows:
        positions[reading_id][member_id] = pct
    return positions


async def current_positions(
    session: AsyncSession, reading_id: int, *, club_id: int
) -> dict[int, Decimal]:
    """Member id to latest `pct` within one reading. `club_id` is required so that a reading id
    from somewhere else can never be answered."""
    return (await current_positions_by_reading(session, club_id, [reading_id]))[reading_id]


async def participants(
    session: AsyncSession, club_id: int, reading_ids: list[int]
) -> list[tuple[int, Member]]:
    """`(reading_id, member)` for everyone who joined one of the readings, in join order."""
    if not reading_ids:
        return []
    rows = await session.execute(
        select(Participation.reading_id, Member)
        .join(Member, Member.id == Participation.member_id)
        .where(
            Participation.club_id == club_id,
            Member.club_id == club_id,
            Participation.reading_id.in_(reading_ids),
        )
        .order_by(Participation.joined_at, Participation.id)
    )
    return [(reading_id, member) for reading_id, member in rows]
