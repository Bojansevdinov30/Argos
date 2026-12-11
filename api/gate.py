"""The access gate: without a valid session, only the gate itself is open (ADR-0001).

The demo has no accounts. One shared access code grants a session: a cookie holding
the time it was issued, signed with a key derived from both the session secret and
the access code. Changing either of them therefore ends every session.

Refusals: API routes, and any request that isn't a page load, get 401 JSON. Pages
redirect to the gate, which sends the visitor back once the code is accepted.

The web app's built assets stay open so the gate page can load. So never bundle data
into the web app: data comes only from the API, behind the gate.
"""

import hashlib
import hmac
import time
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketClose

from api import paths

SESSION_COOKIE = "argos_session"
SESSION_MAX_AGE = 30 * 24 * 60 * 60  # seconds
_PAGE_LOAD_METHODS = frozenset({"GET", "HEAD"})


class Sessions:
    """Checks the access code, and issues and verifies the sessions it grants."""

    def __init__(self, access_code: str, session_secret: str) -> None:
        self._access_code = access_code.strip().encode()
        self._key = hmac.new(session_secret.encode(), self._access_code, hashlib.sha256).digest()

    def admits(self, code: str) -> bool:
        return hmac.compare_digest(code.strip().encode(), self._access_code)

    def issue(self) -> str:
        issued_at = str(int(time.time()))
        return f"{issued_at}.{self._sign(issued_at)}"

    def is_valid(self, token: str | None) -> bool:
        if not token:
            return False
        issued_at, _, signature = token.partition(".")
        if not hmac.compare_digest(signature.encode(), self._sign(issued_at).encode()):
            return False
        return time.time() - int(issued_at) <= SESSION_MAX_AGE

    def _sign(self, message: str) -> str:
        return hmac.new(self._key, message.encode(), hashlib.sha256).hexdigest()


class AccessCode(BaseModel):
    code: str = Field(max_length=256)


def session_routes(sessions: Sessions) -> APIRouter:
    router = APIRouter()

    @router.post(paths.SESSION, status_code=204)
    def open_session(body: AccessCode, request: Request) -> Response:
        """Exchange the access code for a session cookie."""
        if not sessions.admits(body.code):
            raise HTTPException(status_code=401, detail="wrong_access_code")
        response = Response(status_code=204)
        response.set_cookie(
            SESSION_COOKIE,
            sessions.issue(),
            max_age=SESSION_MAX_AGE,
            httponly=True,
            secure=request.url.scheme == "https",
            samesite="lax",
        )
        return response

    return router


class AccessGate:
    """ASGI middleware that refuses every request without a valid session, except the gate's own."""

    def __init__(self, app: ASGIApp, sessions: Sessions) -> None:
        self.app = app
        self.sessions = sessions

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or self._admits(scope):
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await WebSocketClose(code=1008)(scope, receive, send)
        else:
            await _refusal(scope)(scope, receive, send)

    def _admits(self, scope: Scope) -> bool:
        if scope["type"] == "http" and _is_open(scope["method"], scope["path"]):
            return True
        return self.sessions.is_valid(HTTPConnection(scope).cookies.get(SESSION_COOKIE))


def _is_open(method: str, path: str) -> bool:
    """The gate itself: its page, the request that checks the code, and their static assets."""
    if method == "POST":
        return path == paths.SESSION
    if method in _PAGE_LOAD_METHODS:
        return path == paths.GATE or path.startswith(f"{paths.ASSETS}/")
    return False


def _refusal(scope: Scope) -> Response:
    path: str = scope["path"]
    if paths.is_api(path) or scope["method"] not in _PAGE_LOAD_METHODS:
        return JSONResponse({"detail": "session_required"}, status_code=401)
    query = scope["query_string"].decode("latin-1")
    target = f"{path}?{query}" if query else path
    location = paths.GATE if target == "/" else f"{paths.GATE}?next={quote(target, safe='')}"
    return RedirectResponse(location, status_code=303)
