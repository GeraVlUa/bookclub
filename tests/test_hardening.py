"""Production hardening of the HTTP surface: no API map for strangers, and browser-side headers.

`ENV` is the project's one environment switch (`Settings.env`); these tests flip it per test.
The front-end stand-in matters: with a build mounted, an unknown GET path would be answered by
the SPA catch-all with 200, so a path that merely is not registered would look "open".
"""

import pytest
from fastapi.testclient import TestClient

from server.config import get_settings
from server.main import create_app

DOC_PATHS = ["/docs", "/redoc", "/openapi.json"]


@pytest.fixture
def make_client(env, bot_session, tmp_path):
    """A client for the app as configured for `environment`, with a fake front-end build."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<!doctype html><div id="root"></div>')
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('hi')")
    env.setenv("STATIC_DIR", str(tmp_path))
    clients: list[TestClient] = []

    def make(environment: str) -> TestClient:
        env.setenv("ENV", environment)
        get_settings.cache_clear()
        client = TestClient(create_app())
        clients.append(client)
        return client

    yield make


@pytest.mark.parametrize("path", DOC_PATHS)
def test_api_documentation_is_not_served_in_production(make_client, path):
    response = make_client("production").get(path)
    assert response.status_code == 404
    # A 404 from the SPA fallback would be a 200 with the shell; this must be a plain refusal.
    assert '<div id="root"' not in response.text


@pytest.mark.parametrize("path", DOC_PATHS)
def test_api_documentation_is_not_served_in_production_with_a_trailing_slash(make_client, path):
    response = make_client("production").get(path + "/", follow_redirects=True)
    assert response.status_code == 404
    assert '<div id="root"' not in response.text


@pytest.mark.parametrize("path", DOC_PATHS)
def test_api_documentation_is_served_in_development(make_client, path):
    response = make_client("development").get(path)
    assert response.status_code == 200
    assert '<div id="root"' not in response.text  # the real page, not the SPA shell


def test_the_schema_stays_reachable_in_code_in_production(make_client):
    # scripts/generate-types.sh calls app.openapi() directly; that must not depend on the route.
    make_client("production")
    assert "/api/session" in create_app().openapi()["paths"]


def csp(response) -> dict[str, list[str]]:
    policy = response.headers["content-security-policy"]
    directives = {}
    for part in policy.split(";"):
        name, *values = part.split()
        directives[name] = values
    return directives


def test_the_app_shell_carries_security_headers_in_production(make_client):
    r = make_client("production").get("/shelf/2026")
    assert r.status_code == 200 and '<div id="root"' in r.text  # it really is the shell
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "content-security-policy" in r.headers


def test_the_csp_allows_what_the_mini_app_loads(make_client):
    policy = csp(make_client("production").get("/shelf/2026"))
    assert "'self'" in policy["script-src"]
    assert "https://telegram.org" in policy["script-src"]  # telegram-web-app.js
    assert "https://fonts.googleapis.com" in policy["style-src"]  # the font stylesheet
    assert "https://fonts.gstatic.com" in policy["font-src"]  # the font files
    assert "blob:" in policy["img-src"]  # covers are fetched with the token and shown as blobs
    assert policy["connect-src"] == ["'self'"]  # the API is the same origin


def test_the_csp_forbids_inline_and_eval_scripts_and_plugins(make_client):
    policy = csp(make_client("production").get("/shelf/2026"))
    assert "'unsafe-inline'" not in policy["script-src"]
    assert "'unsafe-eval'" not in policy["script-src"]
    assert policy["object-src"] == ["'none'"]
    assert policy["base-uri"] == ["'self'"]


def test_framing_is_left_to_telegram_not_restricted_here(make_client):
    # Telegram frames the app on its web clients, and its documentation does not say from which
    # origins. A guessed frame-ancestors or X-Frame-Options would silently stop the app opening,
    # so neither is set. Whoever adds one must first establish Telegram's origins.
    r = make_client("production").get("/shelf/2026")
    assert "frame-ancestors" not in r.headers["content-security-policy"]
    assert "x-frame-options" not in r.headers


def test_headers_cover_assets_and_api_answers_too(make_client):
    client = make_client("production")
    for path in ("/assets/index-abc123.js", "/health"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.headers["x-content-type-options"] == "nosniff"


def test_development_gets_no_csp_so_swagger_and_vite_keep_working(make_client):
    # The interactive docs load their script from a CDN and run inline code; a policy would
    # break them, and nothing in development is a public surface.
    r = make_client("development").get("/docs")
    assert r.status_code == 200
    assert "content-security-policy" not in r.headers
    assert r.headers["x-content-type-options"] == "nosniff"
