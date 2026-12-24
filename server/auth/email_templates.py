"""User-visible email copy, through the same Fluent bundles as the app."""

from server.i18n import DEFAULT_LOCALE, normalize_locale, t


def _locale(locale: str | None) -> str:
    return normalize_locale(locale) or DEFAULT_LOCALE


def verify_email(locale: str | None, *, code: str, link: str) -> tuple[str, str]:
    """Subject and body for confirming an email address or adding it to an account."""
    loc = _locale(locale)
    return (
        t(loc, "mail-verify-subject"),
        t(loc, "mail-verify-body", code=code, link=link),
    )


def reset_password(locale: str | None, *, code: str, link: str) -> tuple[str, str]:
    loc = _locale(locale)
    return (
        t(loc, "mail-reset-subject"),
        t(loc, "mail-reset-body", code=code, link=link),
    )
