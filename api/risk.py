"""Risk Scores and Risk Indicator results, as the API shows them.

Each result comes with its whole evidence card (docs/indicator-catalogue.md, "Evidence
common to every result"): the common fields, then the indicator's own. The pipeline stores
each `source` with the page and its snapshot's id only; this module adds the snapshot's
fetch time and content hash, and renders the sentence from the code catalogue
(`pipeline.catalogue`) in every language. Risk Indicators are prompts for review, never
verdicts (ADR-0001).
"""

from collections.abc import Collection, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, Literal, NamedTuple
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, Connection, func, select

from db.schema import contract, indicator_result, risk_score, snapshot
from pipeline.catalogue import (
    BUYER_SUPPLIER_PAIR,
    BY_ID,
    CATALOGUE,
    CATALOGUE_VERSION,
    COMPOSITE,
    SCHEME_FAMILIES,
    Indicator,
    Level,
    SchemeFamily,
    State,
    SubjectType,
)


class Score(BaseModel):
    score: float | None  # 0 to 100, unrounded; null when there is no data, never 0
    coverage: float  # 0 to 1: how much of what the score could rest on Argos has


class FamilyScore(Score):
    family: SchemeFamily


class RiskScores(BaseModel):
    """A subject's Risk Scores. Show the families and the coverage with the composite,
    never the composite alone."""

    families: list[FamilyScore]  # Every Scheme Family, in the catalogue's order
    composite: Score  # The mean of the family scores that are not null
    weights_version: int
    run_id: int | None  # The pipeline run that computed them; null if none has


class Texts(BaseModel):
    """A text in each language. Albanian may lag: null until it is translated."""

    mk: str
    en: str
    sq: str | None


class Source(BaseModel):
    """Where a figure was read: the e-nabavki page, and the snapshot that proves it."""

    portal_url: str
    snapshot_id: int
    fetched_at: datetime
    content_hash: str  # SHA-256 of the raw response (ADR-0002)


class EvidenceCard(BaseModel):
    """One Risk Indicator result with its evidence: the common fields here, and the
    indicator's own (its written entry's Evidence table) after them."""

    model_config = ConfigDict(extra="allow")

    indicator_id: str
    indicator_name: Texts
    family: SchemeFamily
    catalogue_version: int
    run_id: int
    level: Level
    subject_key: str
    state: State
    coverage: Literal["data", "no_data"]
    no_data_reason: str | None
    value: float | None
    is_absolute: bool
    sentence: Texts
    source: Source
    parameters: dict[str, Any]


def scores_of(connection: Connection, subject_type: SubjectType, subject_id: str) -> RiskScores:
    """The subject's Risk Scores; a family without a row has no data and coverage 0."""
    return scores_of_each(connection, subject_type, [subject_id])[subject_id]


def scores_of_each(
    connection: Connection, subject_type: SubjectType, subject_ids: Collection[str]
) -> dict[str, RiskScores]:
    """The Risk Scores of each of these subjects of one kind, by id, in one query."""
    stored: dict[str, dict[str, Any]] = {subject_id: {} for subject_id in subject_ids}
    if subject_ids:
        for row in connection.execute(
            select(risk_score).where(
                risk_score.c.subject_type == subject_type,
                risk_score.c.subject_id.in_(subject_ids),
            )
        ):
            stored[row.subject_id][row.family] = row
    return {subject_id: _risk_scores(rows) for subject_id, rows in stored.items()}


def _risk_scores(stored: Mapping[str, Any]) -> RiskScores:
    """Risk Scores from a subject's rows, by family."""
    composite = stored.get(COMPOSITE)
    return RiskScores(
        families=[
            FamilyScore(
                family=family,
                score=stored[family].score if family in stored else None,
                coverage=stored[family].coverage if family in stored else 0.0,
            )
            for family in SCHEME_FAMILIES
        ],
        composite=Score(
            score=composite.score if composite else None,
            coverage=composite.coverage if composite else 0.0,
        ),
        weights_version=composite.weights_version if composite else CATALOGUE_VERSION,
        run_id=composite.run_id if composite else None,
    )


def results_of_tender(connection: Connection, tender_id: UUID) -> list[EvidenceCard]:
    """The results that count for the Tender (its Lots' and its Contracts'), with their
    evidence cards: by indicator, in the catalogue's order, then each indicator's results
    in its own order."""
    return _results(connection, indicator_result.c.tender_id == tender_id)


def pair_results_of_tender(connection: Connection, tender_id: UUID) -> list[EvidenceCard]:
    """The results about the Buyer–Supplier pairs the Tender's Contracts form (its Buyer
    with each of its Suppliers), with their evidence cards. They are about the pairs and
    count for their Buyer and Supplier, never for the Tender."""
    pairs = select(func.concat(contract.c.buyer_id, ":", contract.c.supplier_id)).where(
        contract.c.tender_id == tender_id
    )
    # By the primary key (indicator_id, subject_key): no scan of every result.
    return _results(
        connection,
        indicator_result.c.indicator_id.in_(_PAIR_INDICATORS)
        & indicator_result.c.subject_key.in_(pairs),
    )


def results_of_buyer(connection: Connection, buyer_id: str) -> list[EvidenceCard]:
    """The results that count for the Buyer (its pairs'), with their evidence cards."""
    return _results(connection, indicator_result.c.buyer_id == buyer_id)


def results_of_supplier(connection: Connection, supplier_id: str) -> list[EvidenceCard]:
    """The results that count for the Supplier (its pairs'), with their evidence cards.
    A Supplier that may not receive a Risk Score has none: none is ever written."""
    return _results(connection, indicator_result.c.supplier_id == supplier_id)


def _results(connection: Connection, condition: ColumnElement[bool]) -> list[EvidenceCard]:
    rows = list(connection.execute(select(indicator_result).where(condition)))
    snapshots = _snapshots(connection, {i for row in rows for i in _snapshot_ids(row.evidence)})
    known = [row for row in rows if row.indicator_id in BY_ID]
    known.sort(key=lambda row: _place(BY_ID[row.indicator_id], row.evidence, row.subject_key))
    return [_card(row, snapshots) for row in known]


_CATALOGUE_ORDER = {indicator.id: place for place, indicator in enumerate(CATALOGUE)}
_PAIR_INDICATORS = [
    indicator.id for indicator in CATALOGUE if indicator.level == BUYER_SUPPLIER_PAIR
]


def _place(indicator: Indicator, evidence: Mapping[str, Any], subject_key: str) -> tuple[Any, ...]:
    """Where a result goes in a list: by indicator, then by the evidence fields the indicator
    orders its results by (nulls last), then by subject."""
    fields = [(evidence.get(name) is None, evidence.get(name)) for name in indicator.order_by]
    return (_CATALOGUE_ORDER[indicator.id], *fields, subject_key)


class _Snapshot(NamedTuple):
    """What a source's snapshot proves: when it was fetched, and the hash of its body."""

    fetched_at: datetime
    content_hash: str


def _card(row: Any, snapshots: Mapping[int, _Snapshot]) -> EvidenceCard:
    indicator = BY_ID[row.indicator_id]
    evidence = _complete(row.evidence, snapshots)
    return EvidenceCard.model_validate(
        {
            **evidence,
            "indicator_id": indicator.id,
            "indicator_name": Texts(**vars(indicator.name)),
            "family": row.family,
            "catalogue_version": row.catalogue_version,
            "run_id": row.run_id,
            "level": row.level,
            "subject_key": row.subject_key,
            "state": row.state,
            "coverage": "data" if row.has_data else "no_data",
            "no_data_reason": row.no_data_reason,
            "value": float(row.value) if row.value is not None else None,
            "is_absolute": row.is_absolute,
            "sentence": indicator.sentence(row.state, row.no_data_reason, row.evidence),
            "parameters": dict(indicator.parameters),
        }
    )


def _snapshot_ids(value: Any) -> Iterator[int]:
    """The snapshot ids of every source in the evidence."""
    if isinstance(value, dict):
        source = value.get("source")
        if isinstance(source, dict) and isinstance(source.get("snapshot_id"), int):
            yield source["snapshot_id"]
        for item in value.values():
            yield from _snapshot_ids(item)
    elif isinstance(value, list):
        for item in value:
            yield from _snapshot_ids(item)


def _snapshots(connection: Connection, ids: set[int]) -> dict[int, _Snapshot]:
    if not ids:
        return {}
    return {
        row.id: _Snapshot(row.fetched_at.astimezone(UTC), row.content_hash)
        for row in connection.execute(
            select(snapshot.c.id, snapshot.c.fetched_at, snapshot.c.content_hash).where(
                snapshot.c.id.in_(ids)
            )
        )
    }


def _complete(value: Any, snapshots: Mapping[int, _Snapshot]) -> Any:
    """The evidence with each source's fetch time and hash, and its times in UTC."""
    if isinstance(value, list):
        return [_complete(item, snapshots) for item in value]
    if not isinstance(value, dict):
        return value
    completed: dict[str, Any] = {}
    for key, item in value.items():
        if key == "source" and isinstance(item, dict) and item.get("snapshot_id") in snapshots:
            proof = snapshots[item["snapshot_id"]]
            completed[key] = {**item, **proof._asdict()}
        elif key.endswith("_at") and isinstance(item, str):
            completed[key] = datetime.fromisoformat(item).astimezone(UTC)
        else:
            completed[key] = _complete(item, snapshots)
    return completed
