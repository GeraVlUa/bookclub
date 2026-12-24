"""Browser email/password authentication: register, login, verification, reset, refresh, logout
and linking a Telegram account to an email one.

SMTP is not configured in tests: every endpoint that must send a mail is driven through a
recording stand-in, so the tests prove what would be sent (and that nothing is sent where the
answer must not leak) without a network. The access JWT is user-only and the refresh session is
an HttpOnly cookie scoped to /api/auth; a password reset invalidates both.
"""

import re

import httpx2
import pytest
from sqlalchemy import func, select

from server.auth.rate_limit import auth_limiter
from server.auth.tokens import REFRESH_COOKIE_NAME
from server.config import get_settings
from server.db.models import ExternalProvider, User
from tests.conftest import (
    REQUIRED_ENV,
    bearer,
    make_user,
    sign_init_data,
)

EMAIL = "nova@example.com"
PASSWORD = "correct horse battery"
NEW_PASSWORD = "tabulate cat"

_LINK_RE = re.compile(r"[?&](?:verify_email|reset_password|link_email)=([A-Za-z0-9_-]+)")
_CODE_RE = re.compile(r"code:\s*(\d{6})")


@pytest.fixture(autouse=True)
def fresh_limiter():
    """The rate limiter is process-wide: every test starts and ends with an empty window."""
    auth_limiter.reset()
    yield
    auth_limiter.reset()


@pytest.fixture
async def mail(monkeypatch):
    """The SMTP send, recorded instead of performed. Every sender calls it through the module,
    so one patch covers the auth router and the users router alike."""
    sent: list[dict] = []

    async def fake_send(settings, *, to, subject, body):
        sent.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr("server.auth.mail.send_mail", fake_send)
    return sent


@pytest.fixture
async def app(maker, env, bot_session, tmp_path):
    from server.api.session import get_session
    from server.main import create_app

    env.setenv("STATIC_DIR", str(tmp_path / "no-such-dist"))
    get_settings.cache_clear()
    app = create_app()

    async def override():
        async with maker() as session:
            yield session

    app.dependency_overrides[get_session] = override
    return app


@pytest.fixture
async def api(app):
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def bare_client(app) -> httpx2.AsyncClient:
    """A second client without the first one's cookies, for replaying an old one."""
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://test"
    )


def link_token(body: str) -> str:
    """The one-time secret embedded in the emailed link."""
    return _LINK_RE.search(body).group(1)


def emailed_code(body: str) -> str:
    return _CODE_RE.search(body).group(1)


async def register(api, email=EMAIL, password=PASSWORD, first="Nova", last="Star", **extra):
    return await api.post(
        "/api/auth/register",
        json={"email": email, "password": password, "first_name": first, "last_name": last, **extra},
    )


async def verify_with_code(api, email, sent):
    return await api.post(
        "/api/auth/verify-email",
        json={"email": email, "code": emailed_code(sent[-1]["body"])},
    )


async def verify_with_link(api, sent):
    return await api.post(
        "/api/auth/verify-email", json={"token": link_token(sent[-1]["body"])}
    )


async def login(api, email=EMAIL, password=PASSWORD):
    return await api.post("/api/auth/login", json={"email": email, "password": password})


async def providers_of(maker, user_id: int) -> list[ExternalProvider]:
    async with maker() as session:
        return list(
            (
                await session.scalars(
                    select(ExternalProvider).where(ExternalProvider.user_id == user_id)
                )
            ).all()
        )


# --- register ------------------------------------------------------------------------------------


async def test_register_creates_an_unverified_account_and_mails_a_confirmation(api, maker, mail):
    r = await register(api)
    assert r.status_code == 201, r.text
    assert r.json()["message"]

    async with maker() as session:
        user = await session.scalar(select(User).where(User.first_name == "Nova"))
        assert user is not None and user.last_name == "Star"
        provider = await session.scalar(
            select(ExternalProvider).where(ExternalProvider.user_id == user.id)
        )
        assert provider.provider == "email"
        assert provider.ext_id == EMAIL  # stored normalized
        assert provider.password_hash != PASSWORD  # never the plain password
        assert provider.verified_at is None

    (sent,) = mail
    assert sent["to"] == EMAIL
    assert emailed_code(sent["body"])  # the six-digit code is in the mail
    assert f"verify_email={link_token(sent['body'])}" in sent["body"]


async def test_register_normalizes_the_email(api, maker, mail):
    r = await register(api, email="  Nova@Example.COM  ")
    assert r.status_code == 201, r.text
    (sent,) = mail
    assert sent["to"] == "nova@example.com"
    async with maker() as session:
        provider = await session.scalar(select(ExternalProvider))
        assert provider.ext_id == "nova@example.com"


async def test_registering_the_same_email_twice_is_409(api, maker, mail):
    assert (await register(api)).status_code == 201
    again = await register(api)
    assert again.status_code == 409
    assert len(mail) == 1  # the refused attempt sent nothing


async def test_register_validates_its_fields(api, maker, mail):
    for body in (
        {"email": "nope", "password": PASSWORD, "first_name": "N"},
        {"email": EMAIL, "password": "short", "first_name": "N"},
        {"email": EMAIL, "password": PASSWORD, "first_name": "  "},
    ):
        assert (await api.post("/api/auth/register", json=body)).status_code == 422, body
    assert mail == []
    async with maker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 0


async def test_register_without_smtp_answers_503_and_writes_nothing(api, maker):
    """No mail fixture: the real sender reports SMTP unconfigured, and the account is rolled
    back with it — a half-created account nobody can verify would be worse than none."""
    r = await register(api)
    assert r.status_code == 503
    async with maker() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 0
        assert await session.scalar(select(func.count()).select_from(ExternalProvider)) == 0


# --- login ---------------------------------------------------------------------------------------


async def test_login_before_verification_is_403(api, maker, mail):
    await register(api)
    r = await login(api)
    assert r.status_code == 403
    assert "verify" in r.json()["detail"]


async def test_login_after_verification_answers_a_token_and_a_refresh_cookie(api, maker, mail):
    await register(api)
    assert (await verify_with_code(api, EMAIL, mail)).status_code == 200

    r = await login(api)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["first_name"] == "Nova"
    assert body["clubs"] == []
    assert body["token"]

    # The refresh cookie: opaque value, HttpOnly, scoped to the auth endpoints.
    set_cookie = r.headers["set-cookie"]
    assert REFRESH_COOKIE_NAME in set_cookie
    assert "httponly" in set_cookie.lower()
    assert "path=/api/auth" in set_cookie.lower()

    # The access token is a real one: it restores the session.
    restored = await api.get("/api/session", headers=bearer(body["token"]))
    assert restored.status_code == 200


async def test_login_answers_one_error_for_unknown_email_and_wrong_password(api, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    unknown = await login(api, email="nobody@example.com")
    wrong = await login(api, password="wrong password")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()  # no hint about which half failed


async def test_login_is_rate_limited_per_email(api, maker, mail):
    await register(api)
    # Ten failures in a minute are tolerated; the eleventh is refused.
    for _ in range(10):
        assert (await login(api, password="wrong password")).status_code == 401
    assert (await login(api, password="wrong password")).status_code == 429


# --- email verification --------------------------------------------------------------------------


async def test_verify_with_the_emailed_code_and_then_login(api, maker, mail):
    await register(api)
    r = await verify_with_code(api, EMAIL, mail)
    assert r.status_code == 200, r.text
    async with maker() as session:
        provider = await session.scalar(select(ExternalProvider))
        assert provider.verified_at is not None
    assert (await login(api)).status_code == 200


async def test_verify_with_the_emailed_link(api, maker, mail):
    await register(api)
    r = await verify_with_link(api, mail)
    assert r.status_code == 200, r.text
    assert (await login(api)).status_code == 200


async def test_a_verification_code_or_link_works_once(api, maker, mail):
    await register(api)
    code = emailed_code(mail[-1]["body"])
    link = link_token(mail[-1]["body"])
    assert (await verify_with_code(api, EMAIL, mail)).status_code == 200
    again = await api.post("/api/auth/verify-email", json={"email": EMAIL, "code": code})
    assert again.status_code == 400
    # A second account cannot reuse the first one's link either.
    await register(api, email="other@example.com")
    stolen = await api.post("/api/auth/verify-email", json={"token": link})
    assert stolen.status_code == 400


async def test_verify_with_a_wrong_code_is_400(api, maker, mail):
    await register(api)
    r = await api.post("/api/auth/verify-email", json={"email": EMAIL, "code": "000000"})
    assert r.status_code == 400
    async with maker() as session:
        provider = await session.scalar(select(ExternalProvider))
        assert provider.verified_at is None


async def test_resend_verification_mails_a_new_code(api, maker, mail):
    await register(api)
    old_code = emailed_code(mail[-1]["body"])
    r = await api.post("/api/auth/resend-verification", json={"email": EMAIL})
    assert r.status_code == 202, r.text
    assert len(mail) == 2
    new_code = emailed_code(mail[-1]["body"])
    assert new_code != old_code
    assert (await verify_with_code(api, EMAIL, mail)).status_code == 200


async def test_resend_and_forgot_never_say_whether_an_account_exists(api, maker, mail):
    """One answer for absent, verified and unverified addresses: no enumeration."""
    absent = await api.post("/api/auth/resend-verification", json={"email": "ghost@example.com"})
    assert absent.status_code == 202
    assert mail == []  # nothing sent for an address with no account

    await register(api)
    unverified = await api.post("/api/auth/resend-verification", json={"email": EMAIL})
    assert unverified.status_code == 202
    assert unverified.json() == absent.json()

    await verify_with_code(api, EMAIL, mail)
    before = len(mail)
    verified = await api.post("/api/auth/resend-verification", json={"email": EMAIL})
    assert verified.status_code == 202
    assert verified.json() == absent.json()
    assert len(mail) == before  # a verified address gets no new mail


# --- password reset -------------------------------------------------------------------------------


async def test_forgot_password_mails_only_a_verified_account(api, maker, mail):
    unverified = await api.post("/api/auth/forgot-password", json={"email": EMAIL})
    assert unverified.status_code == 202
    assert mail == []  # nothing to reset before the account is proven

    await register(api)
    await verify_with_code(api, EMAIL, mail)
    before = len(mail)
    r = await api.post("/api/auth/forgot-password", json={"email": EMAIL})
    assert r.status_code == 202, r.text
    assert len(mail) == before + 1
    assert emailed_code(mail[-1]["body"])
    assert f"reset_password={link_token(mail[-1]['body'])}" in mail[-1]["body"]

    # An unknown address: the same generic answer, no mail.
    ghost = await api.post("/api/auth/forgot-password", json={"email": "ghost@example.com"})
    assert ghost.status_code == 202
    assert ghost.json() == r.json()
    assert len(mail) == before + 1


async def test_reset_with_the_code_sets_a_new_password_and_invalidates_everything(
    api, app, maker, mail
):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    old_token = session.json()["token"]
    old_refresh = api.cookies.get(REFRESH_COOKIE_NAME)
    assert old_refresh  # premise: the login left a refresh cookie

    await api.post("/api/auth/forgot-password", json={"email": EMAIL})
    # No sleep: even a token issued in the reset second must be refused.
    r = await api.post(
        "/api/auth/reset-password",
        json={"email": EMAIL, "code": emailed_code(mail[-1]["body"]), "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 200, r.text

    # The new password works; the old one does not.
    assert (await login(api, password=PASSWORD)).status_code == 401
    fresh = await login(api, password=NEW_PASSWORD)
    assert fresh.status_code == 200
    # A sign-in immediately after the reset works (its `iat` is clamped past the threshold).
    assert (
        await api.get("/api/session", headers=bearer(fresh.json()["token"]))
    ).status_code == 200

    # Every token issued before the reset is refused, and so is the old refresh session.
    assert (await api.get("/api/session", headers=bearer(old_token))).status_code == 401
    revoked = bare_client(app)
    gone = await revoked.post(
        "/api/auth/refresh", headers={"Cookie": f"{REFRESH_COOKIE_NAME}={old_refresh}"}
    )
    assert gone.status_code == 401
    await revoked.aclose()


async def test_reset_with_the_link_works_once(api, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    await api.post("/api/auth/forgot-password", json={"email": EMAIL})
    link = link_token(mail[-1]["body"])
    r = await api.post(
        "/api/auth/reset-password", json={"token": link, "new_password": NEW_PASSWORD}
    )
    assert r.status_code == 200, r.text
    assert (await login(api, password=NEW_PASSWORD)).status_code == 200
    reused = await api.post(
        "/api/auth/reset-password", json={"token": link, "new_password": PASSWORD}
    )
    assert reused.status_code == 400


async def test_reset_code_is_bound_to_its_address(api, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    await register(api, email="other@example.com")
    await verify_with_code(api, "other@example.com", mail)
    await api.post("/api/auth/forgot-password", json={"email": EMAIL})
    # Nova's code, presented for the other address: refused.
    r = await api.post(
        "/api/auth/reset-password",
        json={"email": "other@example.com", "code": emailed_code(mail[-1]["body"]),
              "new_password": NEW_PASSWORD},
    )
    assert r.status_code == 400


# --- refresh and logout ----------------------------------------------------------------------------


async def test_refresh_rotates_the_cookie_and_the_old_one_dies(api, app, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    await login(api)
    first = api.cookies.get(REFRESH_COOKIE_NAME)

    r = await api.post("/api/auth/refresh")
    assert r.status_code == 200, r.text
    assert r.json()["token"]
    second = api.cookies.get(REFRESH_COOKIE_NAME)
    assert second != first  # rotated

    # The old cookie is spent; the new one works.
    stale = bare_client(app)
    refused = await stale.post(
        "/api/auth/refresh", headers={"Cookie": f"{REFRESH_COOKIE_NAME}={first}"}
    )
    assert refused.status_code == 401
    await stale.aclose()
    assert (await api.post("/api/auth/refresh")).status_code == 200


async def test_refresh_without_a_cookie_is_401_and_a_garbage_one_is_refused(api, maker, mail):
    assert (await api.post("/api/auth/refresh")).status_code == 401
    r = await api.post(
        "/api/auth/refresh",
        headers={"Cookie": f"{REFRESH_COOKIE_NAME}=not-a-real-session"},
    )
    assert r.status_code == 401


async def test_logout_revokes_the_refresh_session_but_not_the_access_token(
    api, app, maker, mail
):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    token = session.json()["token"]
    refresh = api.cookies.get(REFRESH_COOKIE_NAME)

    out = await api.post("/api/auth/logout")
    assert out.status_code == 204
    assert api.cookies.get(REFRESH_COOKIE_NAME) is None  # the cookie is deleted

    stale = bare_client(app)
    refused = await stale.post(
        "/api/auth/refresh", headers={"Cookie": f"{REFRESH_COOKIE_NAME}={refresh}"}
    )
    assert refused.status_code == 401
    await stale.aclose()
    # The access JWT itself expires on its own: documented, and true.
    assert (await api.get("/api/session", headers=bearer(token))).status_code == 200


# --- /api/auth/me ---------------------------------------------------------------------------------


async def test_me_reports_the_accounts_own_state(api, maker, mail):
    await register(api)
    r = await api.get("/api/auth/me")
    assert r.status_code == 401
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    headers = bearer(session.json()["token"])
    me = await api.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json() == {
        "email": EMAIL,
        "email_verified": True,
        "telegram_linked": False,
    }


# --- linking a Telegram account ------------------------------------------------------------------


async def request_telegram_link(api, headers) -> str:
    """Ask for the deep link and answer its one-time `link_<raw>` token."""
    r = await api.post("/api/users/me/telegram/link", headers=headers)
    assert r.status_code == 200, r.text
    link = r.json()["link"]
    assert link.startswith("https://t.me/bookclub_test_bot/app?startapp=link_")
    return link.removeprefix("https://t.me/bookclub_test_bot/app?startapp=link_")


async def test_link_telegram_from_the_mini_app_completes_the_pair(api, maker, mail, bot_session):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    headers = bearer(session.json()["token"])
    user_id = session.json()["user"]["id"]

    raw = await request_telegram_link(api, headers)
    init = sign_init_data({"id": 555, "first_name": "Telegram Nova"}, REQUIRED_ENV["BOT_TOKEN"])
    r = await api.post("/api/auth/link-telegram", json={"init_data": init, "token": raw})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["id"] == user_id  # the same account, now with two identities
    assert body["token"]

    providers = await providers_of(maker, user_id)
    by_provider = {p.provider: p for p in providers}
    assert by_provider["telegram"].ext_id == "555"
    me = await api.get("/api/auth/me", headers=bearer(body["token"]))
    assert me.json()["telegram_linked"] is True


async def test_linking_twice_is_409(api, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    headers = bearer(session.json()["token"])
    raw = await request_telegram_link(api, headers)
    init = sign_init_data({"id": 555, "first_name": "TG"}, REQUIRED_ENV["BOT_TOKEN"])
    assert (
        await api.post("/api/auth/link-telegram", json={"init_data": init, "token": raw})
    ).status_code == 200
    # The account already has a Telegram link: asking for another is refused.
    r = await api.post("/api/users/me/telegram/link", headers=headers)
    assert r.status_code == 409
    assert "already has a Telegram link" in r.json()["detail"]


async def test_a_telegram_account_of_another_user_cannot_be_linked(api, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    headers = bearer(session.json()["token"])
    raw = await request_telegram_link(api, headers)

    # Telegram id 777 already belongs to someone else.
    await make_user(maker, 777, "Other")
    init = sign_init_data({"id": 777, "first_name": "Other"}, REQUIRED_ENV["BOT_TOKEN"])
    r = await api.post("/api/auth/link-telegram", json={"init_data": init, "token": raw})
    assert r.status_code == 409
    assert "another user" in r.json()["detail"]


async def test_link_telegram_with_a_bad_or_used_token_is_400(api, maker, mail):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    headers = bearer(session.json()["token"])
    raw = await request_telegram_link(api, headers)
    init = sign_init_data({"id": 555, "first_name": "TG"}, REQUIRED_ENV["BOT_TOKEN"])
    assert (
        await api.post("/api/auth/link-telegram", json={"init_data": init, "token": "garbage"})
    ).status_code == 400
    assert (
        await api.post("/api/auth/link-telegram", json={"init_data": init, "token": raw})
    ).status_code == 200
    used = await api.post("/api/auth/link-telegram", json={"init_data": init, "token": raw})
    assert used.status_code == 400


# --- adding an email identity to a Telegram account -----------------------------------------------


async def test_add_email_to_a_telegram_account_and_sign_in_with_it(api, maker, mail):
    opened = await api.post(
        "/api/session",
        json={"init_data": sign_init_data({"id": 43, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])},
    )
    assert opened.status_code == 200
    headers = bearer(opened.json()["token"])
    user_id = opened.json()["user"]["id"]

    r = await api.post(
        "/api/users/me/email", json={"email": EMAIL, "password": PASSWORD}, headers=headers
    )
    assert r.status_code == 201, r.text
    (sent,) = mail
    assert sent["to"] == EMAIL

    assert (await verify_with_code(api, EMAIL, mail)).status_code == 200
    session = await login(api)
    assert session.status_code == 200
    assert session.json()["user"]["id"] == user_id  # one person, two identities

    me = await api.get("/api/auth/me", headers=bearer(session.json()["token"]))
    assert me.json() == {
        "email": EMAIL,
        "email_verified": True,
        "telegram_linked": True,
    }


async def test_add_email_refuses_an_address_already_registered(api, maker, mail):
    await register(api)
    sent_for_registration = len(mail)
    opened = await api.post(
        "/api/session",
        json={"init_data": sign_init_data({"id": 43, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])},
    )
    headers = bearer(opened.json()["token"])
    r = await api.post(
        "/api/users/me/email", json={"email": EMAIL, "password": PASSWORD}, headers=headers
    )
    assert r.status_code == 409
    assert len(mail) == sent_for_registration  # the refused attempt sent nothing


async def test_an_account_with_a_verified_email_cannot_add_another(
    api, maker, mail
):
    await register(api)
    await verify_with_code(api, EMAIL, mail)
    session = await login(api)
    headers = bearer(session.json()["token"])
    r = await api.post(
        "/api/users/me/email",
        json={"email": "second@example.com", "password": PASSWORD},
        headers=headers,
    )
    assert r.status_code == 409
    assert "already has an email" in r.json()["detail"]


async def test_add_email_replaces_an_unverified_attempt(api, maker, mail):
    opened = await api.post(
        "/api/session",
        json={"init_data": sign_init_data({"id": 43, "first_name": "Ann"}, REQUIRED_ENV["BOT_TOKEN"])},
    )
    headers = bearer(opened.json()["token"])
    user_id = opened.json()["user"]["id"]
    assert (
        await api.post(
            "/api/users/me/email", json={"email": "first@example.com", "password": PASSWORD},
            headers=headers,
        )
    ).status_code == 201
    assert (
        await api.post(
            "/api/users/me/email", json={"email": "second@example.com", "password": PASSWORD},
            headers=headers,
        )
    ).status_code == 201
    async with maker() as session:
        providers = list(
            (
                await session.scalars(
                    select(ExternalProvider).where(
                        ExternalProvider.user_id == user_id,
                        ExternalProvider.provider == "email",
                    )
                )
            ).all()
        )
    assert len(providers) == 1
    assert providers[0].ext_id == "second@example.com"  # the pending one was replaced
    # The newest mail is the one that verifies.
    assert (await verify_with_code(api, "second@example.com", mail)).status_code == 200
    assert (await login(api, email="second@example.com")).status_code == 200
    assert (await login(api, email="first@example.com")).status_code == 401