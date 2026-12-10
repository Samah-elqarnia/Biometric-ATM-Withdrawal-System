"""Keep the raw request bytes available to dependencies (E3-5).

The ATM signature covers the SHA-256 of the exact body bytes. FastAPI parses
the body (JSON or multipart form) before running dependencies, and a form
stream cannot be read twice. This pure ASGI middleware therefore records the
chunks while they flow to the application, without buffering ahead of it and
without changing what the route handler receives.
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_CHUNKS = "raw_body_chunks"
_COMPLETE = "raw_body_complete"


class RawBodyRecorder:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        scope[_CHUNKS] = []
        scope[_COMPLETE] = False

        async def recording_receive() -> Message:
            message = await receive()
            if message["type"] == "http.request":
                scope[_CHUNKS].append(message.get("body", b""))
                if not message.get("more_body", False):
                    scope[_COMPLETE] = True
            return message

        await self.app(scope, recording_receive, send)


async def raw_body(request: Request) -> bytes:
    """The exact request body, whether or not the handler already consumed it."""
    scope = request.scope
    if _CHUNKS not in scope:  # middleware absent: fail closed rather than guess
        raise RuntimeError("RawBodyRecorder middleware is not installed")
    if not scope[_COMPLETE]:
        await request.body()  # reads the rest through the recording receive
    return b"".join(scope[_CHUNKS])
