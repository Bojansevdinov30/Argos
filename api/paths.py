"""The service's URL layout, shared by the access gate and the routes it guards."""

API = "/api"  # The JSON API. Every path outside it is a page of the web app.
SESSION = f"{API}/session"  # Exchanges the access code for a session.
GATE = "/gate"  # The web app's page for entering the access code.
ASSETS = "/assets"  # The built web app's static files.


def is_api(path: str) -> bool:
    return path == API or path.startswith(f"{API}/")
