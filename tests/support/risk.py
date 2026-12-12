"""What the API says about Risk Scores, as the seam 2 tests expect it."""

# Every Scheme Family, in the catalogue's order.
FAMILIES = [
    "restrictive_specification",
    "collusion",
    "connected_supplier",
    "price_anomaly",
    "procedural_abuse",
]
NO_FAMILY_DATA = {"score": None, "coverage": 0.0}  # A family, or the composite, without data
