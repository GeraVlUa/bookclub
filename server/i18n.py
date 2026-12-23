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


def normalize_locale(code: str | None) -> str | None:
    """Reduce a locale or Telegram language_code to one we ship, or None."""
    if not code:
        return None
    base = code.replace("_", "-").split("-")[0].lower()
    return base if base in SUPPORTED else None


def resolve_locale(
    user_locale: str | None = None,
    telegram_language_code: str | None = None,
    club_locale: str | None = None,
) -> str:
    """user setting ?? Telegram language_code ?? club locale ?? 'en'."""
    for candidate in (user_locale, telegram_language_code, club_locale):
        normalized = normalize_locale(candidate)
        if normalized is not None:
            return normalized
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
    return set(_bundle(locale)._messages)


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
