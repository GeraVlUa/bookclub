from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.init_data import TelegramUser
from server.db.models import Member


async def upsert_member(session: AsyncSession, club_id: int, user: TelegramUser) -> Member:
    """Create the member on first sight, refresh her profile on every later one.

    A member appears the first time she opens the app (the bot cannot list a group), and two
    first opens can arrive together. Read-then-insert would let both see "absent" and one hit
    the unique constraint, so this is a single `INSERT ... ON CONFLICT DO UPDATE`: the loser
    waits on the winner's row and updates it. `locale` is the member's own choice and is never
    touched here. The caller commits.
    """
    refreshed = {
        "first_name": user.first_name,
        "username": user.username,
        "photo_url": user.photo_url,
        "last_seen_at": func.now(),
    }
    statement = (
        insert(Member)
        .values(club_id=club_id, tg_user_id=user.id, **refreshed)
        .on_conflict_do_update(index_elements=["club_id", "tg_user_id"], set_=refreshed)
        .returning(Member)
        # The row may already be in the session's identity map with older values.
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()
