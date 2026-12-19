def test_api_routes_win_over_the_spa_catch_all(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/api/session").status_code != 200  # not found or not allowed, not index.html


def test_api_routes_win_over_the_spa_catch_all_with_a_front_end_mounted(client_with_fake_dist):
    assert client_with_fake_dist.get("/health").json() == {"status": "ok"}
    r = client_with_fake_dist.get("/api/session")
    assert r.status_code != 200
    assert '<div id="root"' not in r.text


def test_unknown_path_serves_index_html_so_client_routes_survive_reload(client_with_fake_dist):
    r = client_with_fake_dist.get("/shelf/2026")
    assert r.status_code == 200
    assert '<div id="root"' in r.text


def test_index_html_is_never_cached(client_with_fake_dist):
    assert client_with_fake_dist.get("/shelf/2026").headers["cache-control"] == "no-store"


def test_hashed_assets_are_cached_hard(client_with_fake_dist):
    # the fixture writes assets/index-abc123.js into a tmp dir and points the static
    # mount at it: the real Vite build is not available under pytest
    r = client_with_fake_dist.get("/assets/index-abc123.js")
    assert r.status_code == 200
    assert "max-age=31536000" in r.headers["cache-control"]
    assert "immutable" in r.headers["cache-control"]


def test_a_missing_front_end_build_is_skipped_not_fatal(client):
    # Development has no app/dist (Vite builds it, the dev image does not): the API must
    # still boot, and the front end paths are simply not there.
    assert client.get("/health").status_code == 200
    assert client.get("/shelf/2026").status_code == 404


def test_other_methods_on_an_unknown_path_are_404_not_405(client_with_fake_dist):
    assert client_with_fake_dist.post("/shelf/2026").status_code == 404
    assert client_with_fake_dist.head("/shelf/2026").status_code == 200


def test_a_build_without_an_assets_directory_does_not_stop_the_app(client_with_fake_dist, tmp_path):
    (tmp_path / "assets" / "index-abc123.js").unlink()
    (tmp_path / "assets").rmdir()
    assert client_with_fake_dist.get("/health").status_code == 200
    assert client_with_fake_dist.get("/assets/index-abc123.js").status_code == 404


def test_assets_cannot_escape_the_build_directory(client_with_fake_dist, tmp_path):
    # A real file beside the build, so a missing guard would genuinely serve it. Percent-encoded
    # so the client does not normalise the dots away: the asset route must see "../..".
    (tmp_path.parent / "secret.txt").write_text("nope")
    (tmp_path / "secret.txt").write_text("nope")
    for url in (
        "/assets/%2e%2e%2fsecret.txt",
        "/assets/%2e%2e%2f%2e%2e%2fsecret.txt",
        "/assets/%2e%2e%2f%2e%2e%2f%2e%2e%2fsecret.txt",
    ):
        r = client_with_fake_dist.get(url)
        assert r.status_code == 404, url
        assert "nope" not in r.text
