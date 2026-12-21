"""Repository for Progress model operations."""

from decimal import Decimal
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Progress


class ProgressRepository:
    """Repository for Progress model operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, club_id: int, participation_id: int, 
                     pct: Decimal, raw_value: Decimal, raw_unit: str) -> Progress:
        """Create a new progress entry."""
        progress = Progress(
            club_id=club_id, participation_id=participation_id,
            pct=pct, raw_value=raw_value, raw_unit=raw_unit
        )
        self.session.add(progress)
        await self.session.flush()
        return progress

    async def get_latest(self, participation_id: int) -> Progress | None:
        """Get the latest progress row for a participation."""
        result = await self.session.execute(
            select(Progress)
            .where(Progress.participation_id == participation_id)
            .order_by(Progress.id.desc())
        )
        return result.scalar_one_or_none()

    async def get_by_participation(self, participation_id: int) -> list[Progress]:
        """Get all progress rows for a participation."""
        result = await self.session.execute(
            select(Progress).where(Progress.participation_id == participation_id)
        )
        return list(result.scalars().all())

    async def update(self, progress: Progress, pct: Decimal | None = None,
                     raw_value: Decimal | None = None, raw_unit: str | None = None) -> Progress:
        """Update progress entry."""
        if pct is not None:
            progress.pct = pct
        if raw_value is not None:
            progress.raw_value = raw_value
        if raw_unit is not None:
            progress.raw_unit = raw_unit
        await self.session.flush()
        return progress

    async def delete(self, progress: Progress) -> None:
        """Delete progress entry."""
        await self.session.delete(progress)
        await self.session.flush()
