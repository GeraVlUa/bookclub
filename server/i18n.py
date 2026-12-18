"""Translation layer: Fluent bundles per locale and the locale resolution rule.

Importing this module reads no settings and touches no database; the .ftl files
are parsed on first use and cached.
"""

from functools import lru_cache
from pathlib import Path

from fluent.runtime import FluentBundle, FluentResource

SUPPORTED = ("en", "uk")
DEFAULT_LOCALE = "en"
LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"


def resolve_locale(member_locale: str | None, club_locale: str | None) -> str:
    """members.locale ?? clubs.locale ?? 'en', skipping unsupported values."""
    for candidate in (member_locale, club_locale):
        if candidate in SUPPORTED:
            return candidate
    return DEFAULT_LOCALE


@lru_cache(maxsize=None)
def _bundle(locale: str) -> FluentBundle:
    if locale not in SUPPORTED:
        raise KeyError(f"unsupported locale: {locale!r}")
    # use_isolating=False: no invisible bidi marks around interpolated values,
    # which would leak into Telegram messages and string comparisons.
    bundle = FluentBundle([locale], use_isolating=False)
    bundle.add_resource(
        FluentResource((LOCALES_DIR / f"{locale}.ftl").read_text(encoding="utf-8"))
    )
    return bundle


def message_ids(locale: str) -> set[str]:
    return {m for m in _bundle(locale)._messages}


def t(locale: str, key: str, **args) -> str:
    """Render a message. Raises KeyError for a missing message or locale, never the key."""
    bundle = _bundle(locale)
    message = bundle.get_message(key)
    if message is None or message.value is None:
        raise KeyError(f"missing message {key!r} in locale {locale!r}")
    text, errors = bundle.format_pattern(message.value, args)
    if errors:
        raise ValueError(f"error rendering {key!r} in {locale!r}: {errors}")
    return text
