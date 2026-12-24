"""Users endpoints.

- GET /api/users/me - the caller's own profile
- GET /api/users/{user_id} - a profile lookup, for any signed-in caller
- GET/PATCH /api/users/me/settings - the caller's own name, language and time zone
- POST /api/users/me/email - add an email identity to the signed-in account
- POST /api/users/me/telegram/link - ask Telegram to link the signed-in email account

Profiles are member data, not public data: they sit behind the account JWT. Email addresses are
returned only for the caller's own account, never on another user's profile.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_account
from server.auth.email_templates import verify_email as verify_email_content
from server.auth import mail
from server.auth.passwords import hash_password
from server.auth.rate_limit import auth_limiter
from server.auth.tokens import LINK_EMAIL_TTL_SECONDS, LINK_TELEGRAM_TTL_SECONDS
from server.bot import bot as bot_module
from server.config import Settings, get_settings
from server.db.models import Club, ClubMember, ExternalProvider, User
from server.db.queries.auth import (
    create_auth_token,
    get_provider,
)
from server.db.queries.settings import (
    clear_user_setting,
    get_user_settings,
    set_user_setting,
    timezone_exists,
)
from server.db.queries.users import get_provider_for_user
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.auth import AddEmailIn, LinkTelegramOut, MessageOut
from server.schemas.user import (
    UserOut,
    UserSettingsOut,
    UserSettingsPatch,
    user_out,
)

router = APIRouter(prefix="/users", tags=["users"])

MAIL_LIMIT = (5, 3600.0)


async def _mail_locale(session: AsyncSession, user: User) -> str:
    preferences = await get_user_settings(session, user.id)
    telegram = await get_provider_for_user(session, user.id, "telegram")
    return resolve_locale(
        preferences.get("locale"),
        telegram.language_code if telegram is not None else None,
        None,
    )


@router.get("/me", response_model=UserOut)
async def get_me(
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    telegram = await get_provider_for_user(session, user.id, "telegram")
    return user_out(user, telegram)


async def _club_fallback(
    session: AsyncSession, user_id: int, x_club_id: int | None
) -> Club | None:
    """The club behind an optional `X-Club-Id`, when the caller is actually a member."""
    if x_club_id is None:
        return None
    member = await session.get(ClubMember, (x_club_id, user_id))
    if member is None:
        return None
    return await session.get(Club, x_club_id)


def _settings_out(
    user: User,
    preferences: dict,
    telegram,
    club: Club | None,
) -> UserSettingsOut:
    return UserSettingsOut(
        locale=resolve_locale(
            preferences.get("locale"),
            telegram.language_code if telegram is not None else None,
            club.locale if club is not None else None,
        ),
        timezone=preferences.get("timezone") or (club.timezone if club is not None else "UTC"),
        first_name=user.first_name,
        last_name=user.last_name,
    )


@router.get("/me/settings", response_model=UserSettingsOut)
async def get_my_settings(
    user: User = Depends(current_account),
    x_club_id: int | None = Header(default=None, alias="X-Club-Id"),
    session: AsyncSession = Depends(get_session),
) -> UserSettingsOut:
    preferences = await get_user_settings(session, user.id)
    telegram = await get_provider_for_user(session, user.id, "telegram")
    club = await _club_fallback(session, user.id, x_club_id)
    return _settings_out(user, preferences, telegram, club)


@router.patch("/me/settings", response_model=UserSettingsOut)
async def update_my_settings(
    body: UserSettingsPatch,
    user: User = Depends(current_account),
    x_club_id: int | None = Header(default=None, alias="X-Club-Id"),
    session: AsyncSession = Depends(get_session),
) -> UserSettingsOut:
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
    if "first_name" in fields:
        if body.first_name is not None:
            user.first_name = body.first_name
    if "last_name" in fields:
        user.last_name = body.last_name
    await session.commit()
    preferences = await get_user_settings(session, user.id)
    telegram = await get_provider_for_user(session, user.id, "telegram")
    club = await _club_fallback(session, user.id, x_club_id)
    return _settings_out(user, preferences, telegram, club)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: int,
    _user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    telegram = await get_provider_for_user(session, user.id, "telegram")
    return user_out(user, telegram)


@router.post("/me/email", status_code=201, response_model=MessageOut)
async def add_email(
    body: AddEmailIn,
    request: Request,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MessageOut:
    """Add an email/password identity to this account and send the confirmation email."""
    client = request.client.host if request.client else "unknown"
    if not auth_limiter.allow(f"add-email:{client}:{user.id}:{body.email}", *MAIL_LIMIT):
        raise HTTPException(status_code=429, detail="too many requests; try again later")
    existing = await get_provider(session, "email", body.email)
    if existing is not None:
        raise HTTPException(status_code=409, detail="this email is already registered")
    own = await get_provider_for_user(session, user.id, "email")
    if own is not None and own.verified_at is not None:
        raise HTTPException(status_code=409, detail="this account already has an email")
    if own is not None:
        # Replace an unverified attempt rather than leaving two pending addresses.
        own.ext_id = body.email
        own.password_hash = hash_password(body.password)
        own.verified_at = None
        provider = own
    else:
        provider = ExternalProvider(
            user_id=user.id,
            provider="email",
            ext_id=body.email,
            password_hash=hash_password(body.password),
        )
        session.add(provider)
        await session.flush()
    _token, raw, code = await create_auth_token(
        session,
        settings,
        user.id,
        "link_email",
        ttl_seconds=LINK_EMAIL_TTL_SECONDS,
        ext_id=body.email,
        with_code=True,
    )
    locale = await _mail_locale(session, user)
    link = f"{settings.public_url.rstrip('/')}/?link_email={raw}"
    subject, text = verify_email_content(locale, code=code or "", link=link)
    try:
        await mail.send_mail(settings, to=body.email, subject=subject, body=text)
    except mail.EmailNotConfigured:
        await session.rollback()
        raise HTTPException(status_code=503, detail="email sending is not configured") from None
    except Exception:
        await session.rollback()
        raise HTTPException(status_code=502, detail="could not send the verification email") from None
    await session.commit()
    return MessageOut(message="confirm the email address to finish linking")


@router.post("/me/telegram/link", response_model=LinkTelegramOut)
async def request_telegram_link(
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> LinkTelegramOut:
    """Create a one-time deep link; opening it in Telegram links that account here."""
    if await get_provider_for_user(session, user.id, "telegram") is not None:
        raise HTTPException(status_code=409, detail="this account already has a Telegram link")
    try:
        username = (await bot_module.get_bot().me()).username
    except Exception:
        raise HTTPException(status_code=503, detail="the Telegram bot is unavailable") from None
    if username is None:
        raise HTTPException(status_code=503, detail="the Telegram bot username is unknown")
    _token, raw, _code = await create_auth_token(
        session,
        settings,
        user.id,
        "link_telegram",
        ttl_seconds=LINK_TELEGRAM_TTL_SECONDS,
    )
    await session.commit()
    return LinkTelegramOut(
        link=f"https://t.me/{username}/{settings.mini_app_name}?startapp=link_{raw}"
    )
