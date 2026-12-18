import pytest
from fluent.syntax import FluentParser, ast

from server.i18n import LOCALES_DIR, message_ids, resolve_locale, t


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
        (0, "0 книжок"),
        (1, "1 книжка"),
        (2, "2 книжки"),
        (5, "5 книжок"),
        (11, "11 книжок"),  # teens are "many", not "one"
        (12, "12 книжок"),  # ... and not "few"
        (22, "22 книжки"),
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
    assert message_ids("en") == message_ids("uk")


def test_message_called_without_its_argument_raises():
    with pytest.raises(ValueError):
        t("uk", "books-count")


def _number_selectors(path):
    """Yield (message id, variant keys) for every select expression in a file."""
    resource = FluentParser().parse(path.read_text(encoding="utf-8"))
    for entry in resource.body:
        if not isinstance(entry, ast.Message):
            continue
        stack = [entry.value]
        while stack:
            node = stack.pop()
            if isinstance(node, ast.SelectExpression):
                yield entry.id.name, {v.key.name for v in node.variants if isinstance(v.key, ast.Identifier)}
                for variant in node.variants:
                    stack.append(variant.value)
            elif isinstance(node, ast.Pattern):
                stack.extend(e.expression for e in node.elements if isinstance(e, ast.Placeable))
            elif isinstance(node, ast.Placeable):
                stack.append(node.expression)


def test_every_ukrainian_plural_selector_has_all_four_categories():
    required = {"one", "few", "many", "other"}
    for key, variants in _number_selectors(LOCALES_DIR / "uk.ftl"):
        if variants & required:  # a plural selector, not a gender/other switch
            assert required <= variants, f"{key} is missing {required - variants}"
