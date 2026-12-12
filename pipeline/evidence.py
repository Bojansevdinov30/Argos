"""SQL that indicator queries share to build their evidence."""


def source(portal_url: str, snapshot_id: str) -> str:
    """The SQL of a `source` object, from SQL expressions for its page and snapshot id.

    Only these two are stored: the API adds the snapshot's fetch time and content hash
    (docs/indicator-catalogue.md, "Evidence common to every result").
    """
    return f"jsonb_build_object('portal_url', {portal_url}, 'snapshot_id', {snapshot_id})"
