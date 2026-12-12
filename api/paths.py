"""The service's URL layout."""

API = "/api"  # The JSON API. Every path outside it is a page of the web app.
ASSETS = "/assets"  # The built web app's static files.


def is_api(path: str) -> bool:
    return path == API or path.startswith(f"{API}/")
