"""Seam 2, the API: HTTP requests to the FastAPI app, checking the JSON that comes back.

Pattern for every Seam 2 test: fill the run's database through Seam 1 (for example
`load_recorded_notices` from tests/support/portal.py), then make requests as a visitor
without a session (`client`) or with one (`signed_in`).
"""
