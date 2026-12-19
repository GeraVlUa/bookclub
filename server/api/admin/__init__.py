"""Everything under /api/admin. Each endpoint declares `require_admin` itself: rights are
re-read from Telegram on every call, never inferred from being under this prefix.

This package also holds the upload body limit the admin routes share."""

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from server.images import MAX_COVER_BYTES

# The file plus its text fields and multipart framing.
MAX_BODY_BYTES = MAX_COVER_BYTES + 64 * 1024


class _BoundedRequest(Request):
    """A request whose body cannot exceed MAX_BODY_BYTES.

    Starlette parses a multipart body to a temporary file before the endpoint runs, so a check
    inside the endpoint comes after the whole upload was accepted. Counting here stops the read
    itself, whether or not the client announced a Content-Length.
    """

    async def stream(self):
        received = 0
        async for chunk in super().stream():
            received += len(chunk)
            if received > MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="request body is too large")
            yield chunk


class BoundedRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def bounded(request: Request):
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="request body is too large")
            return await handler(_BoundedRequest(request.scope, request.receive))

        return bounded
