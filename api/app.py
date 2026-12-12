"""The Argos web service: the JSON API under /api and the built web app, open to every visitor.

Run it with `uv run uvicorn --factory api.app:create_app` (see README.md).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from starlette.types import ASGIApp

from api import (
    assistant,
    buyers,
    meta,
    models,
    paths,
    rankings,
    sandbox,
    search,
    suppliers,
    tenders,
)
from api.noindex import ROBOTS_META, NoIndex
from api.settings import Settings
from api.web import serve_web_app
from db import make_engine

OPENAPI_URL = f"{paths.API}/openapi.json"
DOCS_URL = f"{paths.API}/docs"


class _NoIndexFastAPI(FastAPI):
    """FastAPI with NoIndex around its whole middleware stack, so that even the 500s
    Starlette's outermost error middleware sends are marked noindex."""

    def build_middleware_stack(self) -> ASGIApp:
        return NoIndex(super().build_middleware_stack())


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = _NoIndexFastAPI(
        title="Argos",
        lifespan=lifespan,
        openapi_url=OPENAPI_URL,
        docs_url=None,  # Served below instead, marked noindex like every page.
        redoc_url=None,
    )
    app.state.engine = engine
    app.state.complete = assistant.make_model(settings)

    app.include_router(meta.router)
    app.include_router(tenders.router)
    app.include_router(suppliers.router)
    app.include_router(buyers.router)
    app.include_router(search.router)
    app.include_router(rankings.router)
    app.include_router(models.router)
    app.include_router(sandbox.router)
    app.include_router(assistant.router)
    app.add_api_route(DOCS_URL, _api_docs_page, include_in_schema=False)
    # Last: the web app's catch-all route would otherwise shadow API routes.
    serve_web_app(app, settings.web_dist)

    # The graph of Awards is about a megabyte of JSON; compressed, about a tenth of that.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    return app


def _api_docs_page() -> HTMLResponse:
    """FastAPI's Swagger UI page, plus the robots meta tag every page carries (ADR-0001)."""
    page = get_swagger_ui_html(openapi_url=OPENAPI_URL, title="Argos API")
    return HTMLResponse(bytes(page.body).decode().replace("<head>", f"<head>\n{ROBOTS_META}", 1))
