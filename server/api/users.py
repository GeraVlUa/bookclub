"""Users endpoints.

- GET /api/users/me - the caller's own profile
- GET /api/users/{user_id} - a profile lookup, for any signed-in caller
- GET/PATCH /api/users/me/settings - the caller's own preferences (language, time zone, name)

All sit behind the session token: profiles are Telegram names and photos, not public data.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_user
from server.db.models import Club, User
from server.db.queries.settings import (
    clear_user_setting,
    get_user_settings,
    set_user_setting,
    timezone_exists,
)
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.user import UserOut, UserSettingsOut, UserSettingsPatch, user_out

router = APIRouter(prefix="/users", tags=["users"])


def _effective_settings(
    user: User, club: Club, preferences: dict[str, Any]
) -> UserSettingsOut:
    return UserSettingsOut(
        locale=resolve_locale(preferences.get("locale"), user.language_code, club.locale),
        timezone=preferences.get("timezone") or club.timezone,
        display_name=preferences.get("display_name") or user.first_name,
    )


@router.get("/me", response_model=UserOut)
async def get_me(
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    user, _club = caller
    preferences = await get_user_settings(session, user.id)
    return user_out(user, preferences.get("display_name"))


@router.get("/me/settings", response_model=UserSettingsOut)
async def get_my_settings(
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserSettingsOut:
    user, club = caller
    preferences = await get_user_settings(session, user.id)
    return _effective_settings(user, club, preferences)


@router.patch("/me/settings", response_model=UserSettingsOut)
async def update_my_settings(
    body: UserSettingsPatch,
    caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserSettingsOut:
    user, club = caller
    fields = body.model_fields_set

    if "timezone" in fields and body.timezone is not None:
        if not await timezone_exists(session, body.timezone):
            raise HTTPException(status_code=422, detail="unknown time zone")

    if "locale" in fields:
        if body.locale is None:
            await clear_user_setting(session, user.id, "locale")
        else:
            await set_user_setting(session, user.id, "locale", body.locale)
    if "timezone" in fields:
        if body.timezone is None:
            await clear_user_setting(session, user.id, "timezone")
        else:
            await set_user_setting(session, user.id, "timezone", body.timezone)
    if "display_name" in fields:
        if body.display_name is None or body.display_name == "":
            await clear_user_setting(session, user.id, "display_name")
        else:
            await set_user_setting(session, user.id, "display_name", body.display_name)
    await session.commit()
    preferences = await get_user_settings(session, user.id)
    return _effective_settings(user, club, preferences)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: int,
    _caller: tuple[User, Club] = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    preferences = await get_user_settings(session, user.id)
    return user_out(user, preferences.get("display_name"))
