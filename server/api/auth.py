"""Browser email/password authentication, email verification, password reset and linking.

Access JWTs carry only the user id and last seven days; a refresh session in an HttpOnly cookie
rotates them. One-time email and Telegram-linking secrets are stored only as keyed hashes.
Unauthenticated paths are rate limited in process and answer generically where enumeration would
otherwise leak whether an account exists.
"""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from server.api.deps import current_account
from server.api.session import resolve_identity, user_payload
from server.auth.email_templates import reset_password as reset_email
from server.auth.email_templates import verify_email as verify_email_content
from server.auth import mail
from server.auth.passwords import hash_password, needs_rehash, verify_password
from server.auth.rate_limit import auth_limiter
from server.auth.tokens import (
    REFRESH_COOKIE_NAME,
    REFRESH_TTL_SECONDS,
    RESET_PASSWORD_TTL_SECONDS,
    VERIFY_EMAIL_TTL_SECONDS,
    issue_token,
)
from server.config import Settings, get_settings
from server.db.models import ExternalProvider, User
from server.db.queries.auth import (
    account_state,
    consume_auth_token,
    create_auth_session,
    create_auth_token,
    create_user,
    get_auth_session,
    get_auth_token_by_code,
    get_auth_token_by_hash,
    get_provider,
    get_provider_for_user,
    revoke_auth_session,
    revoke_user_sessions,
)
from server.db.queries.settings import get_user_settings
from server.db.session import get_session
from server.i18n import resolve_locale
from server.schemas.auth import (
    EmailOnlyIn,
    LinkTelegramIn,
    LoginIn,
    MessageOut,
    RegisterIn,
    ResetPasswordIn,
    VerifyEmailIn,
)
from server.schemas.user import AccountOut, OpenedSessionOut

router = APIRouter(prefix="/auth", tags=["auth"])

# Generous for a real person, tight enough to make brute force and mail bombing expensive.
LOGIN_LIMIT = (10, 60.0)
REGISTER_LIMIT = (5, 3600.0)
MAIL_LIMIT = (5, 3600.0)
VERIFY_LIMIT = (30, 3600.0)


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _limited(request: Request, kind: str, key: str, limit: tuple[int, float]) -> None:
    if not auth_limiter.allow(f"{kind}:{_client(request)}:{key}", *limit):
        raise HTTPException(status_code=429, detail="too many requests; try again later")


def _set_refresh_cookie(response: Response, settings: Settings, raw: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        raw,
        max_age=REFRESH_TTL_SECONDS,
        httponly=True,
        secure=settings.env == "production",
        samesite="lax",
        path="/api/auth",
    )


def _delete_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/api/auth")


async def _opened(
    session: AsyncSession,
    settings: Settings,
    user: User,
    response: Response | None = None,
) -> OpenedSessionOut:
    payload = await user_payload(session, user)
    token = issue_token(settings, user.id, not_before=user.tokens_valid_after)
    if response is not None:
        _session, raw = await create_auth_session(
            session, settings, user.id, ttl_seconds=REFRESH_TTL_SECONDS
        )
        _set_refresh_cookie(response, settings, raw)
        await session.commit()
    return OpenedSessionOut(**payload.model_dump(), token=token)


async def _mail_locale(session: AsyncSession, user: User) -> str:
    preferences = await get_user_settings(session, user.id)
    telegram = await get_provider_for_user(session, user.id, "telegram")
    return resolve_locale(
        preferences.get("locale"),
        telegram.language_code if telegram is not None else None,
        None,
    )


@router.post("/register", status_code=201, response_model=MessageOut)
async def register(
    body: RegisterIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MessageOut:
    """Create an email account. It stays unverified until the emailed code or link is used."""
    _limited(request, "register", body.email, REGISTER_LIMIT)
    existing = await get_provider(session, "email", body.email)
    if existing is not None:
        raise HTTPException(status_code=409, detail="this email is already registered")

    user = await create_user(session, first_name=body.first_name, last_name=body.last_name)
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
        "verify_email",
        ttl_seconds=VERIFY_EMAIL_TTL_SECONDS,
        ext_id=body.email,
        with_code=True,
    )
    locale = await _mail_locale(session, user)
    link = f"{settings.public_url.rstrip('/')}/?verify_email={raw}"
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
    return MessageOut(message="registered; verify your email to continue")


@router.post("/login", response_model=OpenedSessionOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpenedSessionOut:
    _limited(request, "login", body.email, LOGIN_LIMIT)
    provider = await get_provider(session, "email", body.email)
    if provider is None or not verify_password(provider.password_hash, body.password):
        # One answer for both cases: do not confirm whether the account exists.
        raise HTTPException(status_code=401, detail="invalid email or password")
    if provider.verified_at is None:
        raise HTTPException(status_code=403, detail="verify your email first")
    if needs_rehash(provider.password_hash or ""):
        provider.password_hash = hash_password(body.password)
    return await _opened(session, settings, await session.get(User, provider.user_id), response)


@router.post("/verify-email", response_model=MessageOut)
async def verify_email(
    body: VerifyEmailIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MessageOut:
    """Confirm an address with the emailed link token or the six-digit code."""
    _limited(request, "verify", body.email or body.token or "token", VERIFY_LIMIT)
    if body.token:
        token = await get_auth_token_by_hash(session, settings, body.token)
        if token is None or token.purpose not in ("verify_email", "link_email"):
            raise HTTPException(status_code=400, detail="this link is invalid or expired")
        email = token.ext_id or ""
    else:
        if not body.email or not body.code:
            raise HTTPException(status_code=422, detail="email and code are required")
        token = await get_auth_token_by_code(
            session, settings, purpose="verify_email", ext_id=body.email, code=body.code
        )
        if token is None:
            # The same code screen also confirms an email added from a signed-in account.
            token = await get_auth_token_by_code(
                session, settings, purpose="link_email", ext_id=body.email, code=body.code
            )
        if token is None:
            raise HTTPException(status_code=400, detail="this code is invalid or expired")
        email = body.email
    provider = await get_provider(session, "email", email)
    if provider is None or provider.user_id != token.user_id:
        raise HTTPException(status_code=400, detail="this link is invalid or expired")
    provider.verified_at = datetime.now(timezone.utc)
    await consume_auth_token(session, token)
    await session.commit()
    return MessageOut(message="email verified")


@router.post("/resend-verification", status_code=202, response_model=MessageOut)
async def resend_verification(
    body: EmailOnlyIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MessageOut:
    _limited(request, "mail", body.email, MAIL_LIMIT)
    provider = await get_provider(session, "email", body.email)
    # Same answer whether the address is absent or already verified: no enumeration.
    if provider is None or provider.verified_at is not None:
        return MessageOut(message="if this address needs verification, a new email is on its way")
    user = await session.get(User, provider.user_id)
    assert user is not None
    _token, raw, code = await create_auth_token(
        session,
        settings,
        user.id,
        "verify_email",
        ttl_seconds=VERIFY_EMAIL_TTL_SECONDS,
        ext_id=body.email,
        with_code=True,
    )
    locale = await _mail_locale(session, user)
    link = f"{settings.public_url.rstrip('/')}/?verify_email={raw}"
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
    return MessageOut(message="if this address needs verification, a new email is on its way")


@router.post("/forgot-password", status_code=202, response_model=MessageOut)
async def forgot_password(
    body: EmailOnlyIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MessageOut:
    """Start a reset. The answer never says whether the address has an account."""
    _limited(request, "mail", body.email, MAIL_LIMIT)
    provider = await get_provider(session, "email", body.email)
    if provider is not None and provider.verified_at is not None:
        user = await session.get(User, provider.user_id)
        assert user is not None
        _token, raw, code = await create_auth_token(
            session,
            settings,
            user.id,
            "reset_password",
            ttl_seconds=RESET_PASSWORD_TTL_SECONDS,
            ext_id=body.email,
            with_code=True,
        )
        locale = await _mail_locale(session, user)
        link = f"{settings.public_url.rstrip('/')}/?reset_password={raw}"
        subject, text = reset_email(locale, code=code or "", link=link)
        try:
            await mail.send_mail(settings, to=body.email, subject=subject, body=text)
        except mail.EmailNotConfigured:
            await session.rollback()
            raise HTTPException(status_code=503, detail="email sending is not configured") from None
        except Exception:
            await session.rollback()
            raise HTTPException(status_code=502, detail="could not send the reset email") from None
    await session.commit()
    return MessageOut(message="if this address has an account, a reset email is on its way")


@router.post("/reset-password", response_model=MessageOut)
async def reset_password(
    body: ResetPasswordIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MessageOut:
    """Set a new password and invalidate every existing access token and refresh session."""
    _limited(request, "reset", body.email or body.token or "token", VERIFY_LIMIT)
    if body.token:
        token = await get_auth_token_by_hash(session, settings, body.token)
        if token is None or token.purpose != "reset_password":
            raise HTTPException(status_code=400, detail="this link is invalid or expired")
        email = token.ext_id or ""
    else:
        if not body.email or not body.code:
            raise HTTPException(status_code=422, detail="email and code are required")
        token = await get_auth_token_by_code(
            session, settings, purpose="reset_password", ext_id=body.email, code=body.code
        )
        if token is None:
            raise HTTPException(status_code=400, detail="this code is invalid or expired")
        email = body.email
    provider = await get_provider(session, "email", email)
    if provider is None or provider.user_id != token.user_id:
        raise HTTPException(status_code=400, detail="this link is invalid or expired")
    provider.password_hash = hash_password(body.new_password)
    user = await session.get(User, provider.user_id)
    assert user is not None
    # `iat` is whole seconds: refuse everything issued in or before this second, and clamp a
    # fresh sign-in in this same second up to the next one so it works immediately.
    user.tokens_valid_after = datetime.fromtimestamp(int(time.time()) + 1, timezone.utc)
    await revoke_user_sessions(session, user.id)
    await consume_auth_token(session, token)
    await session.commit()
    return MessageOut(message="password changed; sign in again")


@router.post("/refresh", response_model=OpenedSessionOut)
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpenedSessionOut:
    """Rotate the refresh cookie and answer with a fresh seven-day access JWT."""
    raw = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw:
        raise HTTPException(status_code=401, detail="missing refresh session")
    old = await get_auth_session(session, settings, raw)
    if old is None:
        _delete_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="refresh session expired")
    user = await session.get(User, old.user_id)
    if user is None:
        await revoke_auth_session(session, old)
        await session.commit()
        _delete_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="unknown user")
    await revoke_auth_session(session, old)
    return await _opened(session, settings, user, response)


@router.post("/logout", status_code=204, response_model=None)
async def logout(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Revoke this browser's refresh session. The access JWT itself expires on its own."""
    raw = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw:
        auth_session = await get_auth_session(session, settings, raw)
        if auth_session is not None:
            await revoke_auth_session(session, auth_session)
            await session.commit()
    out = Response(status_code=204)
    _delete_refresh_cookie(out)
    return out


@router.get("/me", response_model=AccountOut)
async def my_account(
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
) -> AccountOut:
    """The caller's own account state: email, verification and Telegram link."""
    return await account_state(session, user.id)


@router.post("/link-telegram", response_model=OpenedSessionOut)
async def link_telegram(
    body: LinkTelegramIn,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpenedSessionOut:
    """Complete a browser-requested Telegram link from inside the Telegram mini app."""
    identity = resolve_identity(body.init_data, settings)
    token = await get_auth_token_by_hash(session, settings, body.token)
    if token is None or token.purpose != "link_telegram":
        raise HTTPException(status_code=400, detail="this link is invalid or expired")
    target = await session.get(User, token.user_id)
    if target is None:
        raise HTTPException(status_code=400, detail="this link is invalid or expired")
    if await get_provider_for_user(session, target.id, "telegram") is not None:
        raise HTTPException(status_code=409, detail="this account already has a Telegram link")
    existing = await get_provider(session, "telegram", str(identity.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="this Telegram account belongs to another user")
    session.add(
        ExternalProvider(
            user_id=target.id,
            provider="telegram",
            ext_id=str(identity.id),
            username=identity.username,
            photo_url=identity.photo_url,
            language_code=identity.language_code,
        )
    )
    await consume_auth_token(session, token)
    await session.commit()
    return await _opened(session, settings, target)
