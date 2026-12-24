"""Validation of Telegram Mini App `initData`.

This is the only place Telegram identity enters the system. Browser email/password identity has
its own path in `server/api/auth.py`; a validator that accepts a Telegram forgery would silently
accept the wrong account. Algorithm, from
https://core.telegram.org/bots/webapps ("Validating data received via the Mini App"):

* secret_key = HMAC_SHA256(key=b"WebAppData", msg=bot_token)
* data_check_string = every received field except `hash`, as `key=value`, sorted by key,
  joined with "\\n". The newer `signature` field is NOT removed: it is excluded only for the
  separate Ed25519 (third-party, no bot token) method, which this module does not use.
* hash must equal hex(HMAC_SHA256(key=secret_key, msg=data_check_string)).
* `auth_date` is checked separately: a valid signature never expires on its own.
"""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from pydantic import BaseModel, ValidationError


class InvalidInitData(Exception):
    """The initData string is malformed, forged, or too old."""


class TelegramUser(BaseModel):
    id: int
    first_name: str
    username: str | None = None
    photo_url: str | None = None
    language_code: str | None = None


# initData is read once, at app launch, and exchanged for a session token at once: an hour is far
# more than that needs, and the shorter the window the less a leaked payload is worth. There is
# deliberately no replay store; for a club this size the window is the proportionate defence.
MAX_AGE_SECONDS = 3600


def parse_init_data(raw: str, bot_token: str, max_age_seconds: int = MAX_AGE_SECONDS) -> TelegramUser:
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise InvalidInitData("malformed initData") from exc

    fields: dict[str, str] = {}
    for key, value in pairs:
        if key in fields:
            # A repeated key makes "the" value ambiguous between us and Telegram's signer.
            raise InvalidInitData(f"duplicate field {key!r}")
        fields[key] = value

    supplied = fields.pop("hash", "")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    # Constant time, on bytes, no truthiness shortcut: an empty or missing hash is simply
    # a mismatch, and a non-ASCII one is not a TypeError.
    if not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise InvalidInitData("bad signature")

    # Only after the signature: auth_date is trusted only once it is known to be Telegram's.
    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, ValueError) as exc:
        raise InvalidInitData("missing or non-numeric auth_date") from exc
    # Integer arithmetic: a huge signed auth_date must not overflow into a float error.
    # One-sided on purpose: a future auth_date (clock skew) passes; Telegram stamps the
    # field itself, so it cannot be chosen without the bot token.
    if int(time.time()) - auth_date > max_age_seconds:
        raise InvalidInitData("initData expired")

    try:
        return TelegramUser.model_validate(json.loads(fields["user"]))
    except (KeyError, ValueError, ValidationError) as exc:
        raise InvalidInitData("missing or invalid user") from exc
