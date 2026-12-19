import hashlib
import hmac
import time
from urllib.parse import urlencode

import pytest

from server.auth.init_data import InvalidInitData, parse_init_data
from tests.conftest import sign_init_data

BOT_TOKEN = "123456:TEST-synthetic-token"
USER = {"id": 42, "first_name": "Оля"}


def test_accepts_a_correctly_signed_payload():
    raw = sign_init_data(USER, BOT_TOKEN)
    assert parse_init_data(raw, BOT_TOKEN).id == 42


def test_rejects_a_tampered_field():
    raw = sign_init_data(USER, BOT_TOKEN)
    tampered = raw.replace("%22id%22%3A42", "%22id%22%3A43")
    assert tampered != raw
    with pytest.raises(InvalidInitData):
        parse_init_data(tampered, BOT_TOKEN)


def test_rejects_a_payload_signed_with_another_bot_token():
    raw = sign_init_data(USER, "999:other")
    with pytest.raises(InvalidInitData):
        parse_init_data(raw, BOT_TOKEN)


def test_rejects_a_payload_with_no_hash():
    with pytest.raises(InvalidInitData):
        parse_init_data("user=%7B%22id%22%3A42%7D&auth_date=1", BOT_TOKEN)


def test_rejects_an_empty_hash():
    raw = sign_init_data(USER, BOT_TOKEN)
    emptied = "&".join("hash=" if p.startswith("hash=") else p for p in raw.split("&"))
    with pytest.raises(InvalidInitData):
        parse_init_data(emptied, BOT_TOKEN)


# Review Focus 2: a valid signature stays valid forever; only auth_date says it is stale.
def test_rejects_a_replayed_payload_older_than_the_window():
    raw = sign_init_data(USER, BOT_TOKEN, auth_date=int(time.time()) - 90_000)
    with pytest.raises(InvalidInitData, match="expired"):
        parse_init_data(raw, BOT_TOKEN)


def test_accepts_a_payload_inside_the_window():
    raw = sign_init_data(USER, BOT_TOKEN, auth_date=int(time.time()) - 3_600)
    assert parse_init_data(raw, BOT_TOKEN).id == 42


def _signed_fields(fields: dict[str, str]) -> str:
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


@pytest.mark.parametrize("auth_date", [None, "soon", ""])
def test_rejects_a_missing_or_non_numeric_auth_date(auth_date):
    fields = {"user": '{"id":42,"first_name":"O"}'}
    if auth_date is not None:
        fields["auth_date"] = auth_date
    with pytest.raises(InvalidInitData, match="auth_date"):
        parse_init_data(_signed_fields(fields), BOT_TOKEN)


def test_signature_field_is_part_of_the_hmac_string():
    # Telegram's `signature` is excluded only for the Ed25519 method; for the bot-token
    # HMAC method it is an ordinary field and must be covered by the hash.
    raw = sign_init_data(USER, BOT_TOKEN, signature="abc_DEF-123")
    assert parse_init_data(raw, BOT_TOKEN).id == 42
    forged = raw.replace("abc_DEF-123", "zzz_DEF-123")
    assert forged != raw
    with pytest.raises(InvalidInitData):
        parse_init_data(forged, BOT_TOKEN)


def test_rejects_a_duplicated_field():
    raw = sign_init_data(USER, BOT_TOKEN) + "&auth_date=1"
    with pytest.raises(InvalidInitData):
        parse_init_data(raw, BOT_TOKEN)


def test_rejects_garbage_and_empty_input():
    for raw in ["", "not a query", "&&"]:
        with pytest.raises(InvalidInitData):
            parse_init_data(raw, BOT_TOKEN)


def test_rejects_a_signed_payload_without_a_valid_user():
    for user in ['{"first_name":"O"}', "not json", "[1]"]:
        fields = {"auth_date": str(int(time.time())), "user": user}
        with pytest.raises(InvalidInitData):
            parse_init_data(_signed_fields(fields), BOT_TOKEN)


def test_optional_user_fields_are_parsed():
    user = {"id": 7, "first_name": "A", "username": "a_b", "photo_url": "https://x/y.jpg",
            "language_code": "uk", "is_premium": True}
    parsed = parse_init_data(sign_init_data(user, BOT_TOKEN), BOT_TOKEN)
    assert (parsed.username, parsed.language_code) == ("a_b", "uk")
