"""Signed access tokens and opaque one-time secrets.

Access JWTs carry only the user id plus the standard `iat`/`exp`; the club is chosen per
request with `X-Club-Id` and membership is checked server-side. Refresh tokens and one-time
email/Telegram tokens are random strings stored only as keyed hashes.
"""

import hashlib
import hmac
import secrets
import time
from datetime import datetime

import jwt

from server.config import Settings

JWT_ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60  # a week in browser storage; refresh rotates it
# The refresh session outlives one access token so a returning browser can sign in again without
# repeating the password; every use rotates it and revokes the old value.
REFRESH_TTL_SECONDS = 30 * 24 * 60 * 60
REFRESH_COOKIE_NAME = "bookclub_refresh"

VERIFY_EMAIL_TTL_SECONDS = 24 * 60 * 60
RESET_PASSWORD_TTL_SECONDS = 60 * 60
LINK_EMAIL_TTL_SECONDS = 24 * 60 * 60
LINK_TELEGRAM_TTL_SECONDS = 24 * 60 * 60


def issue_token(
    settings: Settings,
    user_id: int,
    now: int | None = None,
    not_before: datetime | None = None,
) -> str:
    """Sign a user-only access JWT.

    `not_before` is a user's `tokens_valid_after`, set on password reset. The JWT `iat` has
    one-second resolution, so the reset threshold is the first whole second after the reset;
    a login in that same second is clamped up to it and is valid immediately.
    """
    issued = int(time.time()) if now is None else now
    if not_before is not None:
        issued = max(issued, int(not_before.timestamp()))
    claims = {
        "user_id": user_id,
        "iat": issued,
        "exp": issued + TOKEN_TTL_SECONDS,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_token(settings: Settings, token: str) -> tuple[int, int]:
    """Return `(user_id, issued_at)` for a valid signature/expiry, or raise JWT errors."""
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
        # `iat` is required and read below, but not checked against the clock here: a sign-in
        # in the same second as a password reset is clamped one second forward (see `issue_token`).
        options={"require": ["exp", "iat", "user_id"], "verify_iat": False},
    )
    return int(claims["user_id"]), int(claims["iat"])


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_secret(settings: Settings, value: str) -> str:
    """Keyed hash for stored refresh/one-time tokens; never store the raw bearer value."""
    return hmac.new(
        settings.jwt_secret.get_secret_value().encode(),
        value.encode(),
        hashlib.sha256,
    ).hexdigest()
