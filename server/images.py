"""Cover images: everything that touches bytes a person (or a server she names) handed us.

Nothing here believes the sender. A declared Content-Type and a filename are attacker-chosen
and never read; the bytes are decoded, and what is stored is what *we* encoded.
"""

import asyncio
import io
import weakref
from urllib.parse import urljoin

import aiohttp
from PIL import Image, ImageOps, UnidentifiedImageError

from server.url_vetting import PublicOnlyResolver, UnsafeUrl, vet_url

# What a phone gallery photo is, with room to spare; also the cap on a remote download.
MAX_COVER_BYTES = 8 * 1024 * 1024
# Width x height we agree to decode. A tiny PNG can declare 60000 x 60000 and need 10 GB to
# unpack: the size is read from the header, so this check costs nothing. Deliberately below
# Pillow's own limit (about 89 MP), so Pillow's warning never has to be the last line of defence.
# JPEG is decoded at a fraction of its size (`draft`), so it can be large; PNG and WebP are decoded
# whole and then copied twice more (flatten, resize), about 12 bytes a pixel in the worst case.
MAX_JPEG_PIXELS = 30_000_000
MAX_OTHER_PIXELS = 12_000_000
# Decodes running at once. Each can hold a hundred-odd MB, and the default thread pool would let
# thirty of them start together.
MAX_CONCURRENT_RESIZES = 2
# The only formats we will decode. Not SVG (a document that can carry script), not GIF/TIFF/BMP/ICO
# (nothing needs them), not PDF. Pillow identifies a format from the bytes, never from a name.
ACCEPTED_FORMATS = ("JPEG", "PNG", "WEBP")
STORED_MIME = "image/jpeg"
JPEG_QUALITY = 85

FETCH_TIMEOUT_SECONDS = 10.0
MAX_REDIRECTS = 3

class InvalidImage(ValueError):
    """The bytes are not a cover we are willing to store."""


class RemoteImageError(ValueError):
    """The link could not be turned into image bytes, or points somewhere we will not go."""


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    # A cover is stored as JPEG, which has no transparency: composite onto white, not black.
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return image.convert("RGB")


def _resize_cover(data: bytes, max_edge: int) -> bytes:
    try:
        # `formats` restricts which decoders may even try; anything else is "cannot identify".
        with Image.open(io.BytesIO(data), formats=ACCEPTED_FORMATS) as image:
            width, height = image.size  # from the header: nothing is decoded yet
            limit = MAX_JPEG_PIXELS if image.format == "JPEG" else MAX_OTHER_PIXELS
            if width * height > limit:
                raise InvalidImage("image dimensions are too large")
            if image.format == "JPEG":
                # Let the decoder shrink while reading: far less memory for a large photo.
                image.draft("RGB", (max_edge, max_edge))
            image.load()  # a truncated or corrupt file raises here, not later
            image = ImageOps.exif_transpose(image)  # keep the orientation we are about to strip
            image = _flatten_to_rgb(image)
            image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)  # never enlarges
            out = io.BytesIO()
            # A fresh encode carries no EXIF, so GPS coordinates in a phone photo are dropped.
            image.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
            return out.getvalue()
    except InvalidImage:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError,
            SyntaxError, EOFError, TypeError, OverflowError) as error:
        raise InvalidImage("not a JPEG, PNG or WebP image") from error


def resize_cover(data: bytes, max_edge: int = 800) -> tuple[bytes, str]:
    """Decode `data` as an image, scale its longest edge down to `max_edge`, re-encode as JPEG.

    Returns the encoded image and its MIME type. Raises `InvalidImage` for anything that does not
    decode as JPEG, PNG or WebP, whatever the sender called it. Blocking and CPU-bound: callers on
    the event loop use `resize_cover_async`.
    """
    if len(data) > MAX_COVER_BYTES:
        raise InvalidImage("image is too large")
    return _resize_cover(data, max_edge), STORED_MIME


# One semaphore per event loop (a semaphore binds to the loop that first waits on it).
_slots: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


async def resize_cover_async(data: bytes, max_edge: int = 800) -> tuple[bytes, str]:
    loop = asyncio.get_running_loop()
    slots = _slots.setdefault(loop, asyncio.Semaphore(MAX_CONCURRENT_RESIZES))
    async with slots:
        return await asyncio.to_thread(resize_cover, data, max_edge)


# --- fetching a cover from a link ---------------------------------------------------------------


async def fetch_remote_image(
    url: str, *, max_bytes: int = MAX_COVER_BYTES, timeout: float = FETCH_TIMEOUT_SECONDS
) -> bytes:
    """Download `url` and return its bytes, capped at `max_bytes` and `timeout` seconds in total.

    The caller is an admin, but the URL is still attacker-influenced input to a server that sits
    inside our network (the database, cloud metadata): only public addresses are dialled, redirects
    are followed by hand and vetted at every hop, the proxy environment is ignored, and the body is
    cut off at the cap however the server announces its length. What comes back is *not* known to
    be an image: pass it through `resize_cover`.
    """
    connector = aiohttp.TCPConnector(resolver=PublicOnlyResolver(), force_close=True)
    try:
        async with aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=timeout),
            trust_env=False,
            headers={"Accept": "image/jpeg,image/png,image/webp"},
        ) as client:
            current = url
            for _ in range(MAX_REDIRECTS + 1):
                vet_url(current)
                async with client.get(current, allow_redirects=False) as response:
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            raise RemoteImageError("redirect without a location")
                        current = urljoin(current, location)
                        continue
                    if response.status != 200:
                        raise RemoteImageError(f"remote server answered {response.status}")
                    if (response.content_length or 0) > max_bytes:
                        raise RemoteImageError("remote image is too large")
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(64 * 1024):
                        body += chunk
                        if len(body) > max_bytes:
                            raise RemoteImageError("remote image is too large")
                    return bytes(body)
            raise RemoteImageError("too many redirects")
    except RemoteImageError:
        raise
    except UnsafeUrl as error:
        raise RemoteImageError(f"link rejected: {error}") from None
    except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as error:
        raise RemoteImageError("could not download the image") from error
