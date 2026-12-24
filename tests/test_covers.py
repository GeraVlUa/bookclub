"""Cover upload and serving. The bytes are hostile and the endpoint is reachable by anyone who can
open the mini app, so most of these tests are about what is refused, and each refusal test first
proves the same request would have succeeded without the one thing under test (a "premise")."""

import asyncio
from io import BytesIO

import httpx2
import pytest
from aiohttp import web
from PIL import Image
from sqlalchemy import func, select

from server import images, url_vetting
from server.api.books import get_image_fetcher
from server.auth.tokens import issue_token
from server.config import get_settings
from server.db.models import Book, Club, ClubMember, ExternalProvider, User
from server.images import (
    InvalidImage,
    RemoteImageError,
    fetch_remote_image,
    resize_cover,
)
from tests.conftest import (
    club_headers,
    make_club_owner,
    my_member_id,
    sign_in as club_sign_in,
)

ADMIN_ID, MEMBER_ID = 42, 43
# The contract, spelled out here rather than imported: a test that reads the limit from the code
# under test cannot notice the limit being removed.
COVER_LIMIT = 8 * 1024 * 1024


def picture(width: int, height: int, fmt: str = "JPEG", mode: str = "RGB", **save) -> bytes:
    out = BytesIO()
    Image.new(mode, (width, height), "red" if mode != "1" else 0).save(out, format=fmt, **save)
    return out.getvalue()


def form(**extra) -> dict:
    return {"title": "Твоя вина", "author": "М. Р.", "pages": "432", **extra}


class FakeFetcher:
    """Stands in for the network at the dependency seam: answers, or raises, and counts."""

    def __init__(self, answer: bytes | Exception):
        self.answer, self.urls = answer, []

    async def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
async def db(maker):
    async with maker() as session:
        yield session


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


async def sign_in(api, user_id: int, club=None, maker=None) -> dict:
    return await club_sign_in(api, user_id, club=club, maker=maker)


@pytest.fixture
async def admin(api, club, maker):
    """The club's owner: the role, not any Telegram answer, is what opens the admin routes."""
    await make_club_owner(maker, club, ADMIN_ID, "Ann")
    return await sign_in(api, ADMIN_ID, club=club, maker=maker)


@pytest.fixture
async def member(api, club, bot_session, maker):
    return await sign_in(api, MEMBER_ID, club=club, maker=maker)  # plain member


@pytest.fixture
async def other_club(maker):
    """A second club with an owner of its own, and her token."""
    async with maker() as session:
        person = User(first_name="Zoe")
        session.add(person)
        await session.flush()
        session.add(
            ExternalProvider(
                user_id=person.id, provider="telegram", ext_id="900"
            )
        )
        row = Club(tg_chat_id=-1002, title="Another Club", locale="en",
                   owner_id=person.id)
        session.add(row)
        await session.flush()
        session.add(ClubMember(club_id=row.id, user_id=person.id, role="owner"))
        await session.commit()
    row.admin_headers = club_headers(issue_token(get_settings(), person.id), row.id)
    return row


async def make_book(maker, club_id: int, cover: bytes | None = None, **fields) -> Book:
    async with maker() as session:
        book = Book(club_id=club_id, title="T", author="A", pages=100, **fields)
        if cover is not None:
            book.cover_bytes, book.cover_mime = cover, "image/jpeg"
        session.add(book)
        await session.commit()
        return book


async def fresh(maker, book_id: int) -> Book:
    """The row as the database holds it now, read through a session of its own."""
    async with maker() as session:
        return await session.get(Book, book_id)


async def books_in(maker) -> int:
    async with maker() as session:
        return await session.scalar(select(func.count()).select_from(Book))


# --- storing -------------------------------------------------------------------------------------


async def test_upload_stores_a_resized_cover(api, admin, db):
    r = await api.post(
        "/api/admin/books", data=form(), headers=admin,
        files={"cover": ("c.jpg", picture(2000, 3000), "image/jpeg")},
    )
    assert r.status_code == 201
    assert r.json()["has_cover"] is True
    book = await db.get(Book, r.json()["id"])
    stored = Image.open(BytesIO(book.cover_bytes))
    assert stored.format == "JPEG"
    assert stored.size == (533, 800)  # longest edge 800, proportions kept
    assert book.cover_mime == "image/jpeg"
    assert (book.title, book.author, book.pages) == ("Твоя вина", "М. Р.", 432)


async def test_a_book_belongs_to_the_admins_club_and_remembers_who_added_it(api, admin, club, db):
    r = await api.post("/api/admin/books", data=form(), headers=admin)
    book = await db.get(Book, r.json()["id"])
    assert book.club_id == club.id
    added_by = await db.get(User, book.added_by)
    provider = await db.scalar(
        select(ExternalProvider).where(
            ExternalProvider.user_id == added_by.id,
            ExternalProvider.provider == "telegram",
        )
    )
    assert provider.ext_id == str(ADMIN_ID)


async def test_a_book_without_a_cover_is_allowed(api, admin, db):
    r = await api.post("/api/admin/books", data=form(), headers=admin)
    assert r.status_code == 201
    assert r.json()["has_cover"] is False
    book = await db.get(Book, r.json()["id"])
    assert book.cover_bytes is None and book.cover_mime is None


async def test_a_small_image_is_not_enlarged(api, admin, db):
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.png", picture(300, 200, "PNG"), "image/png")})
    book = await db.get(Book, r.json()["id"])
    assert Image.open(BytesIO(book.cover_bytes)).size == (300, 200)


async def test_a_transparent_png_is_flattened_onto_white(api, admin, db):
    out = BytesIO()
    Image.new("RGBA", (40, 40), (255, 0, 0, 0)).save(out, format="PNG")  # fully transparent
    assert Image.open(BytesIO(out.getvalue())).getpixel((20, 20))[3] == 0  # premise
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.png", out.getvalue(), "image/png")})
    book = await db.get(Book, r.json()["id"])
    pixel = Image.open(BytesIO(book.cover_bytes)).getpixel((20, 20))
    assert min(pixel) > 240  # white, not the black a naive convert would give


def test_metadata_such_as_gps_coordinates_does_not_survive_re_encoding():
    source = Image.new("RGB", (100, 100), "blue")
    exif = Image.Exif()
    exif[0x010F] = "SecretPhoneMaker"  # Make
    exif[0x8825] = {1: "N", 2: (50.0, 27.0, 0.0)}  # GPS IFD
    buf = BytesIO()
    source.save(buf, format="JPEG", exif=exif)
    assert b"SecretPhoneMaker" in buf.getvalue()  # premise: the input carries metadata
    out, _ = resize_cover(buf.getvalue())
    assert b"SecretPhoneMaker" not in out
    assert not Image.open(BytesIO(out)).getexif()


def test_exif_orientation_is_applied_before_it_is_stripped():
    source = Image.new("RGB", (200, 100), "blue")  # landscape pixels
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90 to display": the photo is shown as portrait
    buf = BytesIO()
    source.save(buf, format="JPEG", exif=exif)
    out, _ = resize_cover(buf.getvalue())
    assert Image.open(BytesIO(out)).size == (100, 200)


# --- what is accepted is decided on the bytes ----------------------------------------------------


async def test_a_non_image_upload_is_rejected(api, admin, maker):
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("x.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 422
    assert await books_in(maker) == 0


async def test_the_declared_type_and_filename_are_not_believed_when_the_bytes_say_html(
    api, admin, maker
):
    # Premise: the very same declaration with real image bytes is accepted.
    ok = await api.post("/api/admin/books", data=form(), headers=admin,
                        files={"cover": ("cover.jpg", picture(50, 50), "image/jpeg")})
    assert ok.status_code == 201
    bad = await api.post("/api/admin/books", data=form(), headers=admin,
                         files={"cover": ("cover.jpg", b"<html><script>alert(1)</script>",
                                          "image/jpeg")})
    assert bad.status_code == 422
    assert await books_in(maker) == 1


async def test_an_honest_image_is_accepted_whatever_the_client_called_it(api, admin, db):
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("notes.txt", picture(50, 50, "PNG"), "text/plain")})
    assert r.status_code == 201
    book = await db.get(Book, r.json()["id"])
    assert Image.open(BytesIO(book.cover_bytes)).format == "JPEG"
    assert book.cover_mime == "image/jpeg"  # what we encoded, not what she said


SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
       b'<script>alert(document.cookie)</script><rect width="10" height="10"/></svg>')


@pytest.mark.parametrize("declared", ["image/svg+xml", "image/png", "image/jpeg"])
async def test_svg_is_never_stored_whatever_it_is_declared_as(api, admin, maker, declared):
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.svg", SVG, declared)})
    assert r.status_code == 422
    assert await books_in(maker) == 0


@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF"])
async def test_images_in_formats_we_do_not_accept_are_rejected(api, admin, fmt):
    data = picture(20, 20, fmt)
    assert Image.open(BytesIO(data)).format == fmt  # premise: Pillow can read it; we refuse it
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c", data, "image/jpeg")})
    assert r.status_code == 422


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
async def test_the_three_accepted_formats_are_accepted(api, admin, fmt):
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c", picture(20, 20, fmt), "application/octet-stream")})
    assert r.status_code == 201


def test_a_truncated_image_is_rejected():
    good = picture(400, 400, "PNG")
    resize_cover(good)  # premise: the whole file is fine
    with pytest.raises(InvalidImage):
        resize_cover(good[: len(good) // 2])


def test_a_small_file_that_declares_a_huge_canvas_is_rejected_before_it_is_decoded():
    control = picture(3400, 3400, "PNG", mode="1")  # 11.6 MP: under the limit, accepted
    resize_cover(control)
    bomb = picture(4000, 4000, "PNG", mode="1")  # 16 MP: over the limit for PNG
    assert len(bomb) < 100_000  # premise: tiny on the wire, enormous once unpacked
    assert Image.open(BytesIO(bomb)).size == (4000, 4000)
    with pytest.raises(InvalidImage, match="dimensions"):
        resize_cover(bomb)


def test_a_large_jpeg_is_allowed_a_larger_canvas_because_it_decodes_scaled_down():
    resize_cover(picture(6000, 4000))  # 24 MP
    with pytest.raises(InvalidImage, match="dimensions"):
        resize_cover(picture(7000, 5000))  # 35 MP


def test_a_canvas_beyond_pillows_own_limit_is_rejected_too():
    # About 2x Pillow's default limit: Pillow itself raises DecompressionBombError here.
    bomb = picture(14000, 14000, "PNG", mode="1")
    with pytest.raises(InvalidImage):
        resize_cover(bomb)


# --- size limits ---------------------------------------------------------------------------------


async def test_an_upload_far_over_the_limit_is_refused_and_stores_nothing(api, admin, maker):
    big = b"\xff" * (COVER_LIMIT + 1024 * 1024)  # 9 MiB
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.jpg", big, "image/jpeg")})
    assert r.status_code == 413
    assert await books_in(maker) == 0


async def test_a_body_with_no_content_length_is_cut_off_while_it_streams(app, admin, maker):
    consumed = 0
    boundary = "x-boundary"

    async def endless():
        nonlocal consumed
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="title"\r\n\r\nT\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="cover"; '
                f'filename="c.jpg"\r\nContent-Type: image/jpeg\r\n\r\n').encode()
        yield head
        chunk = b"\x00" * (1024 * 1024)
        for _ in range(40):  # 40 MiB if nobody stopped us
            consumed += len(chunk)
            yield chunk

    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as c:
        r = await c.post("/api/admin/books", content=endless(), headers={
            **admin, "Content-Type": f"multipart/form-data; boundary={boundary}"})
    assert r.status_code == 413
    assert "content-length" not in r.request.headers  # premise: chunked, nothing announced
    assert consumed < 20 * 1024 * 1024  # stopped near the limit, nowhere near 40 MiB
    assert await books_in(maker) == 0


async def test_a_file_over_the_cover_limit_is_refused_even_inside_the_body_limit(api, admin, maker):
    over = picture(10, 10) + b"\x00" * (COVER_LIMIT + 100 - len(picture(10, 10)))
    # premise: over the cover limit, but inside the 64 KiB of slack the body limit allows
    assert COVER_LIMIT < len(over) < COVER_LIMIT + 60 * 1024
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.jpg", over, "image/jpeg")})
    assert r.status_code == 413
    assert await books_in(maker) == 0


async def test_a_file_exactly_at_the_limit_is_not_refused_for_its_size(api, admin):
    # Valid JPEG padded with trailing bytes to exactly the limit: decodes fine, so it is stored.
    jpeg = picture(30, 30)
    padded = jpeg + b"\x00" * (COVER_LIMIT - len(jpeg))
    assert len(padded) == COVER_LIMIT
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.jpg", padded, "image/jpeg")})
    assert r.status_code == 201


# --- who may do it -------------------------------------------------------------------------------


async def test_a_plain_member_cannot_add_a_book(api, member, maker):
    r = await api.post("/api/admin/books", data=form(), headers=member,
                       files={"cover": ("c.jpg", picture(50, 50), "image/jpeg")})
    assert r.status_code == 403
    assert await books_in(maker) == 0


async def test_a_plain_member_cannot_edit_a_book(api, member, club, maker, admin):
    book = await make_book(maker, club.id)
    r = await api.patch(f"/api/admin/books/{book.id}", data={"title": "Hijacked"}, headers=member)
    assert r.status_code == 403
    # Premise: the same request from the admin goes through.
    ok = await api.patch(f"/api/admin/books/{book.id}", data={"title": "Fixed"}, headers=admin)
    assert ok.status_code == 200


async def test_without_a_token_nothing_is_possible(api, club, maker):
    book = await make_book(maker, club.id, cover=picture(10, 10))
    assert (await api.post("/api/admin/books", data=form())).status_code == 401
    assert (await api.patch(f"/api/admin/books/{book.id}", data={"title": "x"})).status_code == 401
    assert (await api.get(f"/api/books/{book.id}/cover")).status_code == 401
    assert await books_in(maker) == 1


async def test_a_demoted_owner_loses_the_admin_endpoints_at_once(api, admin, maker, club):
    """Rights are the stored role: taking the ownership away ends the admin routes on the
    very next request, with no cache and no Telegram involved."""
    assert (await api.post("/api/admin/books", data=form(), headers=admin)).status_code == 201
    demoted = await my_member_id(maker, ADMIN_ID)
    original = await my_member_id(maker, 1)  # the fixture's original owner takes it back
    async with maker() as session:
        member_row = await session.get(ClubMember, (club.id, demoted))
        member_row.role = "member"
        (await session.get(Club, club.id)).owner_id = original
        await session.commit()
    r = await api.post("/api/admin/books", data=form(), headers=admin)
    assert r.status_code == 403


# --- cover given as a link -----------------------------------------------------------------------


async def test_a_cover_given_as_a_url_is_fetched_and_stored(api, app, admin, db):
    fetcher = FakeFetcher(picture(2000, 3000))
    app.dependency_overrides[get_image_fetcher] = lambda: fetcher
    r = await api.post("/api/admin/books", data=form(cover_url="https://example.test/c.jpg"),
                       headers=admin)
    assert r.status_code == 201
    assert fetcher.urls == ["https://example.test/c.jpg"]
    book = await db.get(Book, r.json()["id"])
    assert max(Image.open(BytesIO(book.cover_bytes)).size) == 800  # same road as an upload


async def test_a_cover_url_that_is_not_an_image_is_rejected(api, app, admin, maker):
    app.dependency_overrides[get_image_fetcher] = lambda: FakeFetcher(b"<html>")
    r = await api.post("/api/admin/books", data=form(cover_url="https://example.test/x"),
                       headers=admin)
    assert r.status_code == 422
    assert await books_in(maker) == 0


async def test_a_cover_url_that_cannot_be_fetched_is_a_422_not_a_500(api, app, admin):
    app.dependency_overrides[get_image_fetcher] = lambda: FakeFetcher(RemoteImageError("nope"))
    r = await api.post("/api/admin/books", data=form(cover_url="https://example.test/x"),
                       headers=admin)
    assert r.status_code == 422


async def test_a_file_and_a_url_together_are_ambiguous_and_refused(api, app, admin, maker):
    fetcher = FakeFetcher(picture(50, 50))
    app.dependency_overrides[get_image_fetcher] = lambda: fetcher
    r = await api.post("/api/admin/books", data=form(cover_url="https://example.test/c.jpg"),
                       files={"cover": ("c.jpg", picture(50, 50), "image/jpeg")}, headers=admin)
    assert r.status_code == 422
    assert fetcher.urls == []  # and nothing was fetched on her behalf
    assert await books_in(maker) == 0


# --- the fetch itself, against a real local server -------------------------------------------------


class AnyPort:
    def __contains__(self, port) -> bool:
        return True


@pytest.fixture
async def remote(monkeypatch):
    """A local HTTP server that records every request it receives. The port policy is opened up
    for it, so that a refusal in a test can only be about the address, never about the port."""
    monkeypatch.setattr(url_vetting, "ALLOWED_PORTS", AnyPort())
    hits: list[str] = []
    jpeg = picture(1200, 900)

    async def image(request):
        hits.append(request.path)
        return web.Response(body=jpeg, content_type="image/jpeg")

    async def secret(request):
        hits.append(request.path)
        return web.Response(body=jpeg, content_type="image/jpeg")

    async def redirect_to(request):
        hits.append(request.path)
        return web.Response(status=302, headers={"Location": request.query["to"]})

    async def loop_(request):
        hits.append(request.path)
        return web.Response(status=302, headers={"Location": "/loop"})

    async def endless(request):
        hits.append(request.path)
        stream = web.StreamResponse(headers={"Content-Type": "image/jpeg"})
        await stream.prepare(request)
        try:
            for _ in range(1000):
                await stream.write(b"\x00" * 1024 * 1024)
        except ConnectionError:
            pass
        return stream

    async def slow(request):
        hits.append(request.path)
        await asyncio.sleep(5)
        return web.Response(body=jpeg)

    app = web.Application()
    app.router.add_get("/image", image)
    app.router.add_get("/secret", secret)
    app.router.add_get("/redirect", redirect_to)
    app.router.add_get("/loop", loop_)
    app.router.add_get("/endless", endless)
    app.router.add_get("/slow", slow)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    yield type("Remote", (), {"hits": hits, "port": port, "jpeg": jpeg})
    await runner.cleanup()


@pytest.fixture
def loopback_is_public(monkeypatch):
    """Lets only 127.0.0.1 through the public-address check, so the local server is reachable.
    127.0.0.2 stays blocked: it is the stand-in for an internal host."""
    monkeypatch.setattr(url_vetting, "is_public", lambda address: address == "127.0.0.1")


# Every spelling of "this machine" the server's own network stack might still understand. The
# local server listens on all IPv4 addresses, so each one that got through WOULD be answered:
# a refusal below is the vetting, never a connection error.
@pytest.mark.parametrize("host,reason", [
    ("127.0.0.1", "non-public address"),
    ("127.0.0.2", "non-public address"),
    ("localhost", "non-public address"),  # a name: the resolver refuses what it resolves to
    ("127。0。0。1", "non-public address"),  # U+3002: yarl turns it into 127.0.0.1
    ("127．0．0．1", "non-public address"),  # U+FF0E fullwidth full stop
    ("２１３０７０６４３３", "plain DNS name"),  # fullwidth digits for 2130706433
    ("2130706433", "plain DNS name"),
    ("0177.0.0.1", "plain DNS name"),
    ("127.1", "plain DNS name"),
    ("127.0.0.1.", "plain DNS name"),
    ("0x7f000001", "plain DNS name"),
    ("0x7f.0.0.1", "plain DNS name"),
])
async def test_a_link_to_this_machine_is_refused_in_every_spelling_and_never_dialled(
    remote, host, reason
):
    with pytest.raises(RemoteImageError, match=reason):
        await fetch_remote_image(f"http://{host}:{remote.port}/image")
    assert remote.hits == []


async def test_a_redirect_that_spells_loopback_in_unicode_is_refused(remote, loopback_is_public):
    sneaky = f"http://127。0。0。2:{remote.port}/secret"
    with pytest.raises(RemoteImageError, match="non-public address"):
        await fetch_remote_image(f"http://127.0.0.1:{remote.port}/redirect?to={sneaky}")
    assert remote.hits == ["/redirect"]


async def test_the_unicode_spelling_does_reach_the_server_when_nothing_vets_it(remote, monkeypatch):
    # Premise for the tests above: this exact URL is dialled by the client if vetting lets it by.
    monkeypatch.setattr(images, "vet_url", lambda url: None)
    monkeypatch.setattr(url_vetting, "is_public", lambda address: True)
    data = await fetch_remote_image(f"http://127。0。0。1:{remote.port}/image")
    assert data == remote.jpeg and remote.hits == ["/image"]


async def test_the_premise_the_local_server_answers_when_it_is_allowed(remote, loopback_is_public):
    data = await fetch_remote_image(f"http://127.0.0.1:{remote.port}/image")
    assert data == remote.jpeg
    assert remote.hits == ["/image"]


async def test_a_redirect_to_an_internal_address_is_not_followed(remote, loopback_is_public):
    internal = f"http://127.0.0.2:{remote.port}/secret"  # reachable (see fixture), but "private"
    with pytest.raises(RemoteImageError):
        await fetch_remote_image(f"http://127.0.0.1:{remote.port}/redirect?to={internal}")
    assert remote.hits == ["/redirect"]  # /secret was never requested


async def test_a_redirect_to_a_public_enough_address_is_followed(remote, loopback_is_public):
    data = await fetch_remote_image(
        f"http://127.0.0.1:{remote.port}/redirect?to=http://127.0.0.1:{remote.port}/image"
    )
    assert data == remote.jpeg


async def test_a_redirect_loop_ends(remote, loopback_is_public):
    with pytest.raises(RemoteImageError, match="redirects"):
        await fetch_remote_image(f"http://127.0.0.1:{remote.port}/loop")
    assert len(remote.hits) == images.MAX_REDIRECTS + 1


async def test_a_download_with_no_announced_length_stops_at_the_cap(remote, loopback_is_public):
    with pytest.raises(RemoteImageError, match="too large"):
        await fetch_remote_image(f"http://127.0.0.1:{remote.port}/endless", max_bytes=1024 * 1024)


async def test_a_slow_server_is_given_up_on(remote, loopback_is_public):
    with pytest.raises(RemoteImageError):
        await fetch_remote_image(f"http://127.0.0.1:{remote.port}/slow", timeout=0.3)


async def test_an_internal_link_through_the_real_endpoint_is_a_422_and_never_requested(
    api, admin, remote, maker
):
    r = await api.post("/api/admin/books", data=form(cover_url=f"http://127.0.0.1:{remote.port}/image"),
                       headers=admin)
    assert r.status_code == 422
    assert remote.hits == []
    assert await books_in(maker) == 0


# --- serving -------------------------------------------------------------------------------------


async def test_cover_is_served_to_a_member_with_private_caching_and_hardening_headers(
    api, member, club, maker
):
    book = await make_book(maker, club.id, cover=picture(400, 600))
    r = await api.get(f"/api/books/{book.id}/cover", headers=member)
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/jpeg"
    assert Image.open(BytesIO(r.content)).format == "JPEG"
    cache = r.headers["cache-control"]
    assert "private" in cache and "max-age=3600" in cache
    assert "public" not in cache and "immutable" not in cache
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    assert "default-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["cross-origin-resource-policy"] == "same-origin"
    assert r.headers["content-disposition"] == "inline"
    assert "authorization" in r.headers["vary"].lower()


async def test_an_unchanged_cover_revalidates_to_a_304_and_a_replaced_one_does_not(
    api, admin, club, maker
):
    book = await make_book(maker, club.id, cover=picture(400, 600))
    first = await api.get(f"/api/books/{book.id}/cover", headers=admin)
    etag = first.headers["etag"]
    again = await api.get(f"/api/books/{book.id}/cover", headers={**admin, "If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["etag"] == etag
    await api.patch(f"/api/admin/books/{book.id}", headers=admin,
                    files={"cover": ("c.png", picture(300, 300, "PNG", mode="L"), "image/png")})
    changed = await api.get(f"/api/books/{book.id}/cover", headers={**admin, "If-None-Match": etag})
    assert changed.status_code == 200
    assert changed.headers["etag"] != etag


async def test_missing_cover_returns_404_not_an_empty_body(api, member, club, maker):
    book = await make_book(maker, club.id)
    r = await api.get(f"/api/books/{book.id}/cover", headers=member)
    assert r.status_code == 404
    assert r.content != b""  # a JSON error, never a 200 with nothing in it


async def test_an_unknown_book_is_a_404(api, member):
    assert (await api.get("/api/books/999999/cover", headers=member)).status_code == 404


async def test_a_stored_cover_of_an_unexpected_type_is_not_served(api, member, club, maker):
    # Defence in depth: only what our own encoder wrote is ever sent back. A row that holds
    # anything else (a bug, a manual edit) is withheld rather than served inline.
    async with maker() as session:
        book = Book(club_id=club.id, title="T", cover_bytes=SVG, cover_mime="image/svg+xml")
        session.add(book)
        await session.commit()
    assert (await api.get(f"/api/books/{book.id}/cover", headers=member)).status_code == 404


# --- clubs are isolated --------------------------------------------------------------------------


async def test_a_member_of_one_club_cannot_fetch_another_clubs_cover(
    api, admin, member, club, other_club, maker
):
    book = await make_book(maker, club.id, cover=picture(100, 100))
    # Premise: the same id is served to the club that owns it.
    assert (await api.get(f"/api/books/{book.id}/cover", headers=member)).status_code == 200
    r = await api.get(f"/api/books/{book.id}/cover", headers=other_club.admin_headers)
    assert r.status_code == 404  # not 403: the id's existence is not revealed either


async def test_an_admin_of_one_club_cannot_overwrite_or_edit_another_clubs_book(
    api, club, other_club, maker, admin, db
):
    original = picture(100, 100)
    book = await make_book(maker, club.id, cover=original)
    # Premise: the owning club's admin can edit it.
    assert (await api.patch(f"/api/admin/books/{book.id}", headers=admin,
                            data={"title": "Mine"})).status_code == 200
    r = await api.patch(
        f"/api/admin/books/{book.id}", headers=other_club.admin_headers,
        data={"title": "Stolen"},
        files={"cover": ("c.jpg", picture(300, 300), "image/jpeg")},
    )
    assert r.status_code == 404
    book = await fresh(maker, book.id)
    assert (book.title, book.cover_bytes) == ("Mine", original)


async def test_a_book_created_by_another_clubs_admin_lands_in_her_own_club(
    api, club, other_club, db
):
    r = await api.post("/api/admin/books", data=form(), headers=other_club.admin_headers)
    book = await db.get(Book, r.json()["id"])
    assert book.club_id == other_club.id != club.id


# --- editing -------------------------------------------------------------------------------------


async def test_patch_replaces_the_cover_and_keeps_the_rest(api, admin, club, maker, db):
    book = await make_book(maker, club.id, cover=picture(100, 100))
    r = await api.patch(f"/api/admin/books/{book.id}", headers=admin,
                        files={"cover": ("c.jpg", picture(2000, 1000), "image/jpeg")})
    assert r.status_code == 200
    book = await fresh(maker, book.id)
    assert Image.open(BytesIO(book.cover_bytes)).size == (800, 400)
    assert (book.title, book.author, book.pages) == ("T", "A", 100)


async def test_patch_of_text_alone_leaves_the_cover_alone(api, admin, club, maker, db):
    cover = picture(100, 100)
    book = await make_book(maker, club.id, cover=cover)
    r = await api.patch(f"/api/admin/books/{book.id}", headers=admin, data={"title": "New"})
    assert r.json()["title"] == "New" and r.json()["has_cover"] is True
    book = await fresh(maker, book.id)
    assert book.cover_bytes == cover


async def test_a_rejected_replacement_changes_nothing(api, admin, club, maker, db):
    cover = picture(100, 100)
    book = await make_book(maker, club.id, cover=cover)
    r = await api.patch(f"/api/admin/books/{book.id}", headers=admin, data={"title": "New"},
                        files={"cover": ("c.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 422
    book = await fresh(maker, book.id)
    assert (book.title, book.cover_bytes) == ("T", cover)


async def test_the_page_bound_holds_on_edit_too(api, admin, club, maker):
    """Same annotation as creating; pinned here so a change to one cannot loosen the other."""
    book = await make_book(maker, club.id)
    refused = await api.patch(f"/api/admin/books/{book.id}", data={"pages": "10000"}, headers=admin)
    assert refused.status_code == 422
    assert (await fresh(maker, book.id)).pages == 100  # untouched
    # Premise: the longest accepted book goes through on the same route.
    ok = await api.patch(f"/api/admin/books/{book.id}", data={"pages": "9999"}, headers=admin)
    assert ok.status_code == 200
    assert (await fresh(maker, book.id)).pages == 9999


async def test_patching_a_book_that_does_not_exist_is_a_404(api, admin):
    r = await api.patch("/api/admin/books/999999", data={"title": "x"}, headers=admin)
    assert r.status_code == 404


@pytest.mark.parametrize("bad", [{"title": ""}, {"pages": "0"}, {"pages": "abc"},
                                 {"pages": "99999999"}, {"pages": "10000"}, {"title": "x" * 301}])
async def test_nonsense_fields_are_refused(api, admin, maker, bad):
    r = await api.post("/api/admin/books", data={**form(), **bad}, headers=admin)
    assert r.status_code == 422
    assert await books_in(maker) == 0
    # Premise: the longest book the page conversion is exact for is accepted.
    ok = await api.post("/api/admin/books", data={**form(), "pages": "9999"}, headers=admin)
    assert ok.status_code == 201 and await books_in(maker) == 1


async def test_resizes_are_serialised_so_a_burst_cannot_exhaust_memory(monkeypatch):
    import threading, time
    running = peak = 0
    lock = threading.Lock()

    def slow_resize(data, max_edge=800):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return b"x", "image/jpeg"

    monkeypatch.setattr(images, "resize_cover", slow_resize)
    await asyncio.gather(*(images.resize_cover_async(b"") for _ in range(8)))
    assert peak == images.MAX_CONCURRENT_RESIZES == 2


async def test_a_title_of_only_spaces_is_refused_and_a_padded_one_is_trimmed(api, admin, db, maker):
    r = await api.post("/api/admin/books", data={**form(), "title": "   "}, headers=admin)
    assert r.status_code == 422
    assert await books_in(maker) == 0
    ok = await api.post("/api/admin/books", data={**form(), "title": "  Дюна "}, headers=admin)
    assert (await db.get(Book, ok.json()["id"])).title == "Дюна"


async def test_patching_a_title_to_spaces_is_refused(api, admin, club, maker):
    book = await make_book(maker, club.id)
    r = await api.patch(f"/api/admin/books/{book.id}", data={"title": "  "}, headers=admin)
    assert r.status_code == 422
    assert (await fresh(maker, book.id)).title == "T"


async def test_an_empty_file_part_with_no_filename_means_no_cover(api, admin, db):
    # What a browser form sends when no file was chosen. Starlette already reads it as an absent
    # field, so no code of ours is involved: this pins that behaviour against a framework change.
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("", b"", "application/octet-stream")})
    assert r.status_code == 201 and r.json()["has_cover"] is False


async def test_an_empty_file_that_does_have_a_name_is_still_a_bad_cover(api, admin):
    r = await api.post("/api/admin/books", data=form(), headers=admin,
                       files={"cover": ("c.jpg", b"", "image/jpeg")})
    assert r.status_code == 422
