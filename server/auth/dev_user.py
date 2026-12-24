"""The development fake user: the one deliberate authorization bypass in the project.

A developer opening the Telegram entry path outside Telegram has no `initData`. This resolves a
fake Telegram identity for that development-only case; browser users now have their own email
login and do not use this bypass. It is the only code that decides whether the bypass is open.

The gate needs two conditions at once: `ENV` is exactly "development" AND `DEV_FAKE_USER` is
set. Either alone is closed, so a production deployment that leaks the variable stays shut.
Nothing else may read `settings.dev_fake_user` or re-derive this decision.

The result is a plain `TelegramUser`, indistinguishable by shape from a real one, and carries
no rights: club roles and ownership live in `club_members` and `clubs.owner_id`, never here.
"""

import json
import logging

from pydantic import ValidationError

from server.auth.init_data import TelegramUser
from server.config import Settings

logger = logging.getLogger(__name__)


def fake_user(settings: Settings) -> TelegramUser | None:
    # Equality with the literal: not truthiness, not a prefix, not case-insensitive.
    if settings.env != "development" or settings.dev_fake_user is None:
        return None
    # A malformed variable is a refusal, never a crash and never a surprising identity.
    try:
        user = TelegramUser.model_validate(json.loads(settings.dev_fake_user), strict=True)
        if user.id <= 0:
            raise ValueError("id must be positive")
    except (ValueError, ValidationError):
        # Reachable only in development, and does not echo the value: without it a typo in the
        # variable shows up as an unexplained 401.
        logger.warning("DEV_FAKE_USER is set but is not a valid user; the fake user is disabled")
        return None
    return user
