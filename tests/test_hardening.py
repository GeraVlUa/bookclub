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
