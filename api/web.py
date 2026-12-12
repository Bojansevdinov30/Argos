"""The built web app (web/dist), served by the same service as the API.

The web app is a single page: every path outside /api gets its index.html, and the
app decides what to show (the gate at /gate, the home page with the ranked lists at /).
The access gate in front of all this decides who gets which page.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from api import paths


def serve_web_app(app: FastAPI, dist: Path) -> None:
    """Serve the built assets and, at every other path outside /api, the web app's page.

    Call this after including every API router: its catch-all route must come last.
    """
    if (dist / "assets").is_dir():
        app.mount(paths.ASSETS, StaticFiles(directory=dist / "assets"), name="assets")
    index = dist / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Response:
        if paths.is_api(f"/{path}"):
            raise HTTPException(status_code=404)
        if not index.is_file():
            return JSONResponse({"detail": "web_app_not_built"}, status_code=503)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
