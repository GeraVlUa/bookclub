"""Recording and removing Telegram group installations of the bot."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import ChatInstallation


async def record_installation(
    session: AsyncSession, tg_chat_id: int, title: str
) -> ChatInstallation:
    """Record or reactivate the bot installation in a group."""
    statement = (
        insert(ChatInstallation)
        .values(tg_chat_id=tg_chat_id, title=title)
        .on_conflict_do_update(
            index_elements=["tg_chat_id"],
            set_={"title": title, "installed_at": func.now(), "removed_at": None},
        )
        .returning(ChatInstallation)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()


async def mark_removed(session: AsyncSession, tg_chat_id: int) -> None:
    """Mark the bot as removed from a group."""
    await session.execute(
        update(ChatInstallation)
        .where(ChatInstallation.tg_chat_id == tg_chat_id)
        .values(removed_at=func.now())
    )


async def active_installations(session: AsyncSession) -> list[ChatInstallation]:
    """Return all active (not removed) installations."""
    return list(
        (
            await session.scalars(
                select(ChatInstallation)
                .where(ChatInstallation.removed_at.is_(None))
                .order_by(ChatInstallation.id)
            )
        ).all()
    )
