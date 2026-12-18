import pytest

from server.i18n import resolve_locale, t


@pytest.mark.parametrize(
    "member,club,expected",
    [
        ("uk", "en", "uk"),  # the member's override wins
        (None, "uk", "uk"),  # otherwise the club
        (None, None, "en"),  # otherwise English
    ],
)
def test_locale_resolution_order(member, club, expected):
    assert resolve_locale(member, club) == expected


def test_unknown_locale_falls_back_to_english():
    assert resolve_locale("de", None) == "en"


def test_unsupported_member_locale_falls_through_to_the_club():
    assert resolve_locale("de", "uk") == "uk"


@pytest.mark.parametrize(
    "n,expected",
    [
        (1, "1 книжка"),
        (2, "2 книжки"),
        (5, "5 книжок"),
        (21, "21 книжка"),
        (1.5, "1,5 книжки"),  # fraction: "other" category, decimal comma
    ],
)
def test_ukrainian_plural_categories(n, expected):
    assert t("uk", "books-count", count=n) == expected


def test_english_plural():
    assert t("en", "books-count", count=1) == "1 book"
    assert t("en", "books-count", count=5) == "5 books"


def test_missing_key_raises_rather_than_rendering_the_key():
    with pytest.raises(KeyError):
        t("en", "no-such-key")


def test_unsupported_locale_raises():
    with pytest.raises(KeyError):
        t("de", "books-count", count=1)


def test_both_locales_carry_the_same_keys():
    from server.i18n import message_ids

    assert message_ids("en") == message_ids("uk")
