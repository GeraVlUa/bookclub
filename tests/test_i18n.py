import pytest
from fluent.syntax import FluentParser, ast

from server.i18n import LOCALES_DIR, message_ids, resolve_locale, t


@pytest.mark.parametrize(
    "user_locale,telegram,club,expected",
    [
        ("uk", "en", "en", "uk"),  # the user's own setting wins
        (None, "uk", "en", "uk"),  # otherwise Telegram's language
        (None, "uk-UA", "en", "uk"),  # Telegram may send a region suffix
        (None, None, "uk", "uk"),  # otherwise the club
        (None, None, None, "en"),  # otherwise English
        ("de", "uk", "en", "uk"),  # unsupported settings fall through
        (None, "de", "uk", "uk"),
        (None, "de", "fr", "en"),
    ],
)
def test_locale_resolution_order(user_locale, telegram, club, expected):
    assert resolve_locale(user_locale, telegram, club) == expected


def test_unknown_locale_falls_back_to_english():
    assert resolve_locale("de", None, None) == "en"


def test_unsupported_user_locale_falls_through_to_telegram_then_club():
    assert resolve_locale("de", "uk", "en") == "uk"
    assert resolve_locale("de", "fr", "uk") == "uk"


@pytest.mark.parametrize(
    "n,expected",
    [
        (0, "0 книжок"),
        (1, "1 книжка"),
        (2, "2 книжки"),
        (5, "5 книжок"),
        (11, "11 книжок"),  # teens are "many", not "one"
        (12, "12 книжок"),  # ... and not "few"
        (21, "21 книжка"),
        (22, "22 книжки"),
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
    assert message_ids("en") == message_ids("uk")


def test_message_called_without_its_argument_raises():
    with pytest.raises(ValueError):
        t("uk", "books-count")


def _selectors(resource):
    """Yield (message id, variant keys) for every select expression, attributes included."""
    for entry in resource.body:
        if not isinstance(entry, ast.Message):
            continue
        stack = [entry.value] + [attr.value for attr in entry.attributes]
        while stack:
            node = stack.pop()
            if node is None:
                continue
            if isinstance(node, ast.SelectExpression):
                keys = {v.key.name for v in node.variants if isinstance(v.key, ast.Identifier)}
                yield entry.id.name, keys
                stack.extend(v.value for v in node.variants)
            elif isinstance(node, ast.Pattern):
                stack.extend(e.expression for e in node.elements if isinstance(e, ast.Placeable))
            elif isinstance(node, ast.Placeable):
                stack.append(node.expression)


def test_every_ukrainian_plural_selector_has_all_four_categories():
    resource = FluentParser().parse((LOCALES_DIR / "uk.ftl").read_text(encoding="utf-8"))
    junk = [e for e in resource.body if isinstance(e, ast.Junk)]
    assert not junk, f"uk.ftl has unparsable entries: {[j.content for j in junk]}"

    required = {"one", "few", "many", "other"}
    # `other` is also the default of non-plural switches (gender, ...), so a select
    # counts as a plural selector only if it uses at least one of one/few/many.
    plural = [(k, v) for k, v in _selectors(resource) if v & {"one", "few", "many"}]
    assert plural, "no plural selector found: books-count exists, so the walk is broken"
    for key, variants in plural:
        assert required <= variants, f"{key} is missing {required - variants}"
