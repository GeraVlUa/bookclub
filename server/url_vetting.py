"""Decides whether the server may open a connection to a URL a person handed us.

The URL is vetted in the form the HTTP client will actually dial: yarl's normalised host, not
whatever `urlsplit` makes of the raw string. They differ (U+3002 "。" becomes ".", for one), and
a check on the wrong one is a check on nothing. Anything that is not either a canonical IP
literal or a plain DNS name is refused outright, so no spelling of an address (`127.1`,
`2130706433`, `0177.0.0.1`, `127.0.0.1.`, `0x7f000001`) is left for a parser to interpret.
"""

import ipaddress
import re
import socket

import aiohttp
from aiohttp.abc import AbstractResolver
from yarl import URL

ALLOWED_PORTS = {80, 443}

# Letters, digits and inner hyphens in dot-separated labels: no trailing dot, no empty label.
_DNS_NAME = re.compile(r"^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
# A final label that inet_aton would read as part of a number ("1", "0177", "0x7f000001").
_NUMERIC_LABEL = re.compile(r"^(\d+|0x[0-9a-f]*)$")


class UnsafeUrl(ValueError):
    """The URL is malformed or points somewhere the server must not connect to."""


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is loopback, however it is spelled
    return ip.is_global


def vet_url(url: str) -> None:
    """Raise `UnsafeUrl` unless `url` is an http(s) URL to a web port on a public host.

    Names are only checked for shape here; what they resolve to is the resolver's job.
    """
    try:
        parsed = URL(url)
        host, port = parsed.raw_host, parsed.port  # port: explicit, or the scheme's default
    except (ValueError, UnicodeError):
        raise UnsafeUrl("link is not a valid URL") from None
    if parsed.scheme not in ("http", "https") or not host:
        raise UnsafeUrl("link must be an http(s) URL")
    if port not in ALLOWED_PORTS:
        raise UnsafeUrl("link uses an unusual port")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        if not _DNS_NAME.match(host) or _NUMERIC_LABEL.match(host.rsplit(".", 1)[-1]):
            raise UnsafeUrl("link host is not a plain DNS name or canonical IP address") from None
        return
    if not is_public(str(literal)):
        raise UnsafeUrl("link points to a non-public address")


class PublicOnlyResolver(AbstractResolver):
    """Resolves names, then drops every answer that is not a public address.

    The connector dials exactly what this returns, so there is no gap between "checked" and
    "connected" for a DNS-rebinding name to slip through.
    """

    def __init__(self) -> None:
        self._inner = aiohttp.ThreadedResolver()

    async def resolve(self, host: str, port: int = 0, family: int = socket.AF_INET):
        answers = await self._inner.resolve(host, port, family)
        public = [a for a in answers if is_public(a["host"])]
        if not public:
            raise UnsafeUrl("link points to a non-public address")
        return public

    async def close(self) -> None:
        await self._inner.close()
