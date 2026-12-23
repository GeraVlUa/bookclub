"""The gate in front of every server-side fetch of a link a person supplied. Each refusal asserts
its reason, so a test cannot pass because something else (a connection error, a parse failure)
happened to stop the request first."""

import pytest

from server.url_vetting import PublicOnlyResolver, UnsafeUrl, is_public, vet_url


@pytest.mark.parametrize("url", [
    "https://example.test/c.jpg", "http://example.test:80/c.jpg", "https://a-b.example.test:443/",
    "http://93.184.216.34/c.jpg", "https://[2606:4700::1111]/", "https://xn--e1afmkfd.test/",
    "https://пример.test/c.jpg",  # an internationalised name is fine: yarl punycodes it
])
def test_ordinary_public_links_pass(url):
    vet_url(url)


@pytest.mark.parametrize("url,reason", [
    ("file:///etc/passwd", "http"), ("ftp://example.test/c.jpg", "http"),
    ("gopher://example.test/", "http"), ("http:///nohost", "http"), ("not a url", "http"),
    ("http://example.test:5432/c.jpg", "port"), ("http://example.test:22/", "port"),
    ("http://127.0.0.1/", "non-public"), ("http://10.0.0.5/", "non-public"),
    ("http://169.254.169.254/latest/meta-data/", "non-public"), ("http://0.0.0.0/", "non-public"),
    ("http://[::1]/", "non-public"), ("http://[::ffff:127.0.0.1]/", "non-public"),
    ("http://[::ffff:10.0.0.1]/", "non-public"), ("http://[fe80::1]/", "non-public"),
    ("http://[fd00::1]/", "non-public"),
    # Unicode full stops: urlsplit sees a "name", yarl (and so the client) dials 127.0.0.1.
    ("http://127。0。0。1/", "non-public"), ("http://169。254。169。254/", "non-public"),
    ("http://127｡0｡0｡1/", "non-public"), ("http://127．0．0．1/", "non-public"),
    # Non-canonical numeric spellings are refused whatever address they would mean.
    ("http://2130706433/", "plain DNS"), ("http://0177.0.0.1/", "plain DNS"),
    ("http://127.1/", "plain DNS"), ("http://127.0.0.1./", "plain DNS"),
    ("http://0x7f000001/", "plain DNS"), ("http://0x7f.0.0.1/", "plain DNS"),
    ("http://1.2.3/", "plain DNS"), ("http://example.test./", "plain DNS"),
    ("http://exa_mple.test/", "plain DNS"), ("http://-a.test/", "plain DNS"),
])
def test_unsafe_links_are_refused_with_their_reason(url, reason):
    vet_url("https://example.test/c.jpg")  # premise: the gate is not simply refusing everything
    with pytest.raises(UnsafeUrl, match=reason):
        vet_url(url)


@pytest.mark.parametrize("address,public", [
    ("93.184.216.34", True), ("2606:4700::1111", True),
    ("127.0.0.1", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
    ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False),
    ("::1", False), ("fe80::1", False), ("fc00::1", False), ("::ffff:127.0.0.1", False),
])
def test_what_counts_as_public(address, public):
    assert is_public(address) is public


async def test_the_resolver_refuses_a_name_that_resolves_to_this_machine():
    with pytest.raises(UnsafeUrl, match="non-public"):
        await PublicOnlyResolver().resolve("localhost", 80)


async def test_the_resolver_passes_a_public_answer_through(monkeypatch):
    async def answers(self, host, port=0, family=2):
        return [{"hostname": host, "host": "10.0.0.1", "port": port, "family": 2, "proto": 6, "flags": 0},
                {"hostname": host, "host": "93.184.216.34", "port": port, "family": 2, "proto": 6, "flags": 0}]

    resolver = PublicOnlyResolver()
    monkeypatch.setattr(type(resolver._inner), "resolve", answers)
    result = await resolver.resolve("rebinding.example.test", 80)
    assert [a["host"] for a in result] == ["93.184.216.34"]  # the private answer is dropped
