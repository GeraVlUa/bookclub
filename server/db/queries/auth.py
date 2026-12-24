"""Database work for browser accounts, one-time tokens and refresh sessions.

Only hashes of refresh/one-time secrets are stored. Callers commit; this module never does.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.auth.tokens import (
    hash_secret,
    new_code,
    new_secret,
)
from server.config import Settings
from server.db.models import AuthSession, AuthToken, ExternalProvider, User
from server.schemas.user import AccountOut


async def create_user(
    session: AsyncSession, *, first_name: str, last_name: str | None = None
) -> User:
    user = User(first_name=first_name, last_name=last_name)
    session.add(user)
    await session.flush()
    return user


async def get_provider(session: AsyncSession, provider: str, ext_id: str) -> ExternalProvider | None:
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


async def account_state(session: AsyncSession, user_id: int) -> AccountOut:
    email = await get_provider_for_user(session, user_id, "email")
    telegram = await get_provider_for_user(session, user_id, "telegram")
    return AccountOut(
        email=email.ext_id if email is not None else None,
        email_verified=email is not None and email.verified_at is not None,
        telegram_linked=telegram is not None,
    )


async def create_auth_token(
    session: AsyncSession,
    settings: Settings,
    user_id: int,
    purpose: str,
    *,
    ttl_seconds: int,
    ext_id: str | None = None,
    payload: dict | None = None,
    with_code: bool = False,
) -> tuple[AuthToken, str, str | None]:
    """Create and return `(row, raw_token, raw_code)`; only their hashes are stored."""
    raw = new_secret()
    code = new_code() if with_code else None
    row = AuthToken(
        user_id=user_id,
        purpose=purpose,
        token_hash=hash_secret(settings, raw),
        code_hash=hash_secret(settings, code) if code is not None else None,
        ext_id=ext_id,
        payload=payload,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
    )
    session.add(row)
    await session.flush()
    return row, raw, code


async def get_auth_token_by_hash(
    session: AsyncSession, settings: Settings, raw: str
) -> AuthToken | None:
    token_hash = hash_secret(settings, raw)
    return await session.scalar(
        select(AuthToken).where(
            AuthToken.token_hash == token_hash,
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > datetime.now(timezone.utc),
        )
    )


async def get_auth_token_by_code(
    session: AsyncSession,
    settings: Settings,
    *,
    purpose: str,
    ext_id: str,
    code: str,
) -> AuthToken | None:
    code_hash = hash_secret(settings, code)
    return await session.scalar(
        select(AuthToken).where(
            AuthToken.purpose == purpose,
            AuthToken.ext_id == ext_id,
            AuthToken.code_hash == code_hash,
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > datetime.now(timezone.utc),
        )
    )


async def consume_auth_token(session: AsyncSession, token: AuthToken) -> None:
    token.used_at = datetime.now(timezone.utc)
    await session.flush()


async def create_auth_session(
    session: AsyncSession, settings: Settings, user_id: int, *, ttl_seconds: int
) -> tuple[AuthSession, str]:
    raw = new_secret()
    row = AuthSession(
        user_id=user_id,
        token_hash=hash_secret(settings, raw),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
    )
    session.add(row)
    await session.flush()
    return row, raw


async def get_auth_session(
    session: AsyncSession, settings: Settings, raw: str
) -> AuthSession | None:
    token_hash = hash_secret(settings, raw)
    return await session.scalar(
        select(AuthSession).where(
            AuthSession.token_hash == token_hash,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(timezone.utc),
        )
    )


async def revoke_auth_session(session: AsyncSession, auth_session: AuthSession) -> None:
    auth_session.revoked_at = datetime.now(timezone.utc)
    await session.flush()


async def revoke_user_sessions(session: AsyncSession, user_id: int) -> None:
    await session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
