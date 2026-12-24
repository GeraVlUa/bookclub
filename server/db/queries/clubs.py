"""Club lookups: by invite code, by linked chat, and the clubs a user belongs to."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Club, ClubMember


async def get_by_invite_code(session: AsyncSession, invite_code: str) -> Club | None:
    """The club behind an invite code, or None. Codes are unique by constraint."""
    return await session.scalar(select(Club).where(Club.invite_code == invite_code))


async def get_club_by_chat(session: AsyncSession, tg_chat_id: int) -> Club | None:
    """The club linked to a group, or None when the group is unlinked or linked elsewhere."""
    return await session.scalar(select(Club).where(Club.tg_chat_id == tg_chat_id))


async def clubs_for_user(session: AsyncSession, user_id: int) -> list[Club]:
    """The clubs `user_id` belongs to, oldest first. Pure database work: no Telegram calls."""
    return list(
        (
            await session.scalars(
                select(Club)
                .join(ClubMember, ClubMember.club_id == Club.id)
                .where(ClubMember.user_id == user_id)
                .order_by(Club.id)
            )
        ).all()
    )
