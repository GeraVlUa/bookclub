"""The time zone dictionary and the user's own key-value preferences."""

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from server.db.models import Timezone, UserSetting


async def list_timezones(session: AsyncSession) -> list[str]:
    """Every supported IANA zone, as the dictionary table defines them."""
    return list((await session.scalars(select(Timezone.name).order_by(Timezone.name))).all())


async def timezone_exists(session: AsyncSession, name: str) -> bool:
    """Whether `name` is one of the rows in the time zone dictionary."""
    return (
        await session.scalar(select(Timezone.name).where(Timezone.name == name))
    ) is not None


async def get_user_settings(session: AsyncSession, user_id: int) -> dict[str, Any]:
    """All of one user's settings as `{key: value}`."""
    rows = await session.execute(
        select(UserSetting.key, UserSetting.value).where(UserSetting.user_id == user_id)
    )
    return {key: value for key, value in rows}


async def set_user_setting(
    session: AsyncSession, user_id: int, key: str, value: Any
) -> None:
    """Insert or replace one setting. The caller commits."""
    statement = (
        insert(UserSetting)
        .values(user_id=user_id, key=key, value=value)
        .on_conflict_do_update(
            index_elements=["user_id", "key"], set_={"value": value}
        )
    )
    await session.execute(statement)


async def clear_user_setting(session: AsyncSession, user_id: int, key: str) -> None:
    """Remove one setting, returning it to its fallback. The caller commits."""
    await session.execute(
        delete(UserSetting).where(
            UserSetting.user_id == user_id, UserSetting.key == key
        )
    )


async def display_name_overrides(
    session: AsyncSession, user_ids: list[int]
) -> dict[int, str]:
    """`{user_id: display_name}` for the users that chose one; missing means use first_name."""
    if not user_ids:
        return {}
    rows = await session.execute(
        select(UserSetting.user_id, UserSetting.value).where(
            UserSetting.user_id.in_(user_ids), UserSetting.key == "display_name"
        )
    )
    return {
        user_id: value
        for user_id, value in rows
        if isinstance(value, str) and value
    }
