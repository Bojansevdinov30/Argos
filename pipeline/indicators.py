"""The indicator engine: every Risk Indicator of the code catalogue, computed for a run.

Only the latest run's results are kept. The engine removes the previous run's and writes
its own in the caller's transaction, so readers see either the old results or the new,
never half of each. Each indicator's query runs in the database and its rows go straight
into `indicator_result`: no row travels to the pipeline and back.

The engine also keeps a rule of the written catalogue that no indicator may break: a
Buyer–Supplier pair result is never written for a Supplier that may not receive a Risk
Score, as such a pair's result would be a Risk Indicator about a party that could be a
natural person. Its Buyer loses that pair's signal, a known gap.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, delete, text

from db.schema import indicator_result
from pipeline.catalogue import (
    BUYER_SUPPLIER_PAIR,
    CATALOGUE_VERSION,
    STATES,
    Indicator,
    supplier_may_receive_a_risk_score,
)

# The Supplier of a pair result, from its key {buyer_id}:{supplier_id}: after the first ":",
# as a Buyer's id has none.
_PAIR_SUPPLIER = "substr(r.subject_key, strpos(r.subject_key, ':') + 1)"


def compute_indicators(
    connection: Connection, run_id: int, catalogue: tuple[Indicator, ...]
) -> None:
    """Replace every indicator result with this run's, for the indicators in `catalogue`."""
    connection.execute(delete(indicator_result))
    for indicator in catalogue:
        binds: dict[str, Any] = {
            **_bound(indicator.parameters),
            **{state: state for state in STATES},
            "indicator_id": indicator.id,
            "family": indicator.family,
            "level": indicator.level,
            "is_absolute": indicator.is_absolute,
            "run_id": run_id,
            "catalogue_version": CATALOGUE_VERSION,
        }
        connection.execute(
            text(
                "insert into indicator_result (indicator_id, subject_key, family, level, state,"
                " value, is_absolute, has_data, no_data_reason, tender_id, buyer_id,"
                " supplier_id, evidence, run_id, catalogue_version)"
                " select :indicator_id, r.subject_key, :family, :level, r.state, r.value,"
                " :is_absolute, r.state <> :no_data, r.no_data_reason, r.tender_id,"
                " r.buyer_id, r.supplier_id, r.evidence, :run_id, :catalogue_version"
                f" from ({indicator.results_query}) r{_kept(indicator)}"
            ),
            binds,
        )


def _kept(indicator: Indicator) -> str:
    """The condition on the results the engine keeps of the indicator's query."""
    if indicator.level != BUYER_SUPPLIER_PAIR:
        return ""
    return (
        f" where exists (select from supplier s where s.id = {_PAIR_SUPPLIER}"
        f" and {supplier_may_receive_a_risk_score('s')})"
    )


def _bound(parameters: Mapping[str, Any]) -> dict[str, Any]:
    """The parameters as the query binds them: lists as Postgres arrays."""
    return {
        name: list(value) if isinstance(value, list | tuple) else value
        for name, value in parameters.items()
    }
