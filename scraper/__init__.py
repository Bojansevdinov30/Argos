"""The scraper: fetches raw responses from e-nabavki and the other public sources.

Everything fetched goes, unchanged, into the append-only snapshot log (ADR-0002); the
pipeline turns snapshots into core tables. Tests never hit live websites: they replay
recorded responses, with personal data masked.
"""
