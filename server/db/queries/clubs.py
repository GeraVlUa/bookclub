from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Club


async def register_club(session: AsyncSession, tg_chat_id: int, title: str) -> Club:
    """Create the club when the bot first joins a group; on a re-add, only refresh its title.

    A group can be removed from and added back to, and Telegram replays updates, so this runs
    more than once per chat. A single `INSERT ... ON CONFLICT DO UPDATE` keeps it safe when two
    deliveries race. The conflict branch touches `title` and nothing else: `locale` and
    `timezone` are the club's own choices and `created_at` is its history, so a re-add must not
    reset them. A new row takes the column defaults (`locale` en, `timezone` UTC). The caller
    commits.
    """
    statement = (
        insert(Club)
        .values(tg_chat_id=tg_chat_id, title=title)
        .on_conflict_do_update(index_elements=["tg_chat_id"], set_={"title": title})
        .returning(Club)
        # The row may already be in the session's identity map with older values.
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()


async def get_club_by_chat(session: AsyncSession, tg_chat_id: int) -> Club | None:
    return await session.scalar(select(Club).where(Club.tg_chat_id == tg_chat_id))


async def active_club_for_selection(session: AsyncSession, club_id: int) -> Club | None:
    """A club whose bot installation is currently active in its group."""
    from server.db.models import ChatInstallation
    return await session.scalar(
        select(Club)
        .join(ChatInstallation, ChatInstallation.club_id == Club.id)
        .where(Club.id == club_id, ChatInstallation.removed_at.is_(None))
    )


async def set_club_locale(session: AsyncSession, club_id: int, locale: str) -> Club:
    """The caller commits and has already validated `locale`."""
    return await _set(session, club_id, locale=locale)


async def set_club_timezone(session: AsyncSession, club_id: int, timezone: str) -> Club:
    """The caller commits and has already validated `timezone`."""
    return await _set(session, club_id, timezone=timezone)


async def _set(session: AsyncSession, club_id: int, **values: str) -> Club:
    statement = (
        update(Club)
        .where(Club.id == club_id)
        .values(**values)
        .returning(Club)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()
