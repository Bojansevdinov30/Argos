"""Keep search engines away: the demo is hidden from them (ADR-0001)."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

ROBOTS = "noindex, nofollow"
# The same, for HTML pages to carry in their <head> (web/index.html has it too).
ROBOTS_META = f'<meta name="robots" content="{ROBOTS}">'


class NoIndex:
    """ASGI middleware that adds `X-Robots-Tag: noindex, nofollow` to every HTTP response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_robots(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Robots-Tag"] = ROBOTS
            await send(message)

        await self.app(scope, receive, send_with_robots)
