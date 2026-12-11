"""Seam 2, the API: HTTP requests to the FastAPI app, checking the JSON that comes back.

Pattern for every Seam 2 test: fill the run's database through Seam 1 (run the
pipeline, on recorded fixtures once there are any), then make requests as a visitor
without a session (`client`) or with one (`signed_in`).
"""
