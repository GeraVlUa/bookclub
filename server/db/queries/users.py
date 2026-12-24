from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.init_data import TelegramUser
from server.db.models import ClubMember, ExternalProvider, User


async def get_provider(
    session: AsyncSession, provider: str, ext_id: str
) -> ExternalProvider | None:
    return await session.scalar(
        select(ExternalProvider).where(
            ExternalProvider.provider == provider,
            ExternalProvider.ext_id == ext_id,
        )
    )


async def get_provider_for_user(
    session: AsyncSession, user_id: int, provider: str
) -> ExternalProvider | None:
    return await session.scalar(
        select(ExternalProvider).where(
            ExternalProvider.user_id == user_id,
            ExternalProvider.provider == provider,
        )
    )


async def telegram_profiles(
    session: AsyncSession, user_ids: list[int]
) -> dict[int, ExternalProvider]:
    if not user_ids:
        return {}
    rows = (
        await session.scalars(
            select(ExternalProvider).where(
                ExternalProvider.user_id.in_(user_ids),
                ExternalProvider.provider == "telegram",
            )
        )
    ).all()
    return {row.user_id: row for row in rows}


async def upsert_telegram_user(
    session: AsyncSession, tg_user: TelegramUser
) -> User:
    """Create the global user on first sight, refresh her Telegram profile later.

    The provider row is upserted atomically so two simultaneous first opens cannot create two
    users for one Telegram id. A user's name, once created, stays hers to edit.
    """
    candidate = User(first_name=tg_user.first_name)
    session.add(candidate)
    await session.flush()
    provider_values = {
        "user_id": candidate.id,
        "provider": "telegram",
        "ext_id": str(tg_user.id),
        "username": tg_user.username,
        "photo_url": tg_user.photo_url,
        "language_code": tg_user.language_code,
    }
    statement = (
        insert(ExternalProvider)
        .values(**provider_values)
        .on_conflict_do_update(
            index_elements=["provider", "ext_id"],
            set_={
                "username": tg_user.username,
                "photo_url": tg_user.photo_url,
                "language_code": tg_user.language_code,
                "updated_at": func.now(),
            },
        )
        .returning(ExternalProvider.user_id)
    )
    owner_id = await session.scalar(statement)
    if owner_id != candidate.id:
        # The provider already belonged to someone: drop the candidate we just created.
        await session.delete(candidate)
        await session.flush()
    user = await session.get(User, owner_id)
    assert user is not None
    return user


# Kept as the descriptive old name for any call site that still uses it.
upsert_user = upsert_telegram_user


async def upsert_club_member(
    session: AsyncSession,
    club_id: int,
    user_id: int,
    role: str | None = None,
    settings: dict | None = None,
) -> ClubMember:
    """Make `user_id` a member of `club_id`, refreshing `updated_at`.

    Idempotent: an existing membership keeps its role and settings — they are only set on
    the way in (the club creator enters as owner), never changed by a later open.
    """
    values: dict = {"club_id": club_id, "user_id": user_id, "updated_at": func.now()}
    if role is not None:
        values["role"] = role
    if settings is not None:
        values["settings"] = settings
    statement = (
        insert(ClubMember)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["club_id", "user_id"],
            set_={"updated_at": func.now()},
        )
        .returning(ClubMember)
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(statement)).one()


upsert_club_user = upsert_club_member


async def get_club_member(
    session: AsyncSession, club_id: int, user_id: int
) -> ClubMember | None:
    """The membership row, or None when the user is not a member of the club."""
    return await session.get(ClubMember, (club_id, user_id))


get_club_user = get_club_member
