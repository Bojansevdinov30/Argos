"""Seam 1, the scorer: the Risk Scores a pipeline run leaves in risk_score.

The worked examples follow the written catalogue's Scoring section
(docs/indicator-catalogue.md): a family's score is 100 × the weighted mean of the strengths
of its indicators with data; its coverage is the weighted mean of their coverages; a family
with no data is null, never 0; the composite is the mean of the families with a score, and
its coverage the mean of all five families' coverages.

Notice 21617/2026 has Lots 1 to 5. The contracts recording's two records cover Lots 1, 2
and 3 of notice 16185/2026, one offer each; relabelled, they cover those Lots of 21617/2026.
"""

from typing import Any

import pytest
from sqlalchemy import Engine

import pipeline
from tests.support import contracts, records
from tests.support.contracts import case, relabelled
from tests.support.databases import rows
from tests.support.portal import RECORDING, load_recorded_notices
from tests.support.records import changed

X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, Lots 1 to 5
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided


def scores(engine: Engine, subject_id: str) -> list[tuple[Any, ...]]:
    return rows(
        engine,
        "select subject_type, family, score, coverage from risk_score"
        ' where subject_id = :id order by family collate "C"',
        id=subject_id,
    )


def test_a_tender_whose_lots_with_data_all_had_one_offer_scores_100_with_partial_coverage(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    contracts.load(
        database, *(relabelled(record, "21617/2026") for record in contracts.recorded_contracts())
    )

    # Lots 1-3 triggered, Lots 4 and 5 without a Contract record: strength 3/3, coverage 3/5.
    assert scores(database, X_RAY_SUPPLIES) == [
        ("tender", "composite", 100.0, pytest.approx(0.6 / 5)),
        ("tender", "procedural_abuse", 100.0, pytest.approx(0.6)),
    ]


def test_a_tender_scores_the_share_of_its_lots_with_data_that_are_triggered(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    contracts.load(
        database,
        relabelled(contracts.recorded_contracts()[1], "21617/2026"),  # Lot 3: one offer
        relabelled(case("awarded-the-higher-of-two-offers"), "21617/2026"),  # Lot 1: two offers
    )

    # Lot 1 not triggered, Lot 3 triggered, Lots 2, 4 and 5 without data.
    assert scores(database, X_RAY_SUPPLIES) == [
        ("tender", "composite", pytest.approx(50.0), pytest.approx(0.4 / 5)),
        ("tender", "procedural_abuse", pytest.approx(50.0), pytest.approx(0.4)),
    ]


def test_a_tender_whose_lots_had_two_offers_or_more_scores_0_not_no_data(
    database: Engine,
) -> None:
    load_recorded_notices(database)
    contracts.load(database, relabelled(case("awarded-the-higher-of-two-offers"), "21618/2026"))

    assert scores(database, COMPUTERS) == [
        ("tender", "composite", 0.0, pytest.approx(1 / 5)),
        ("tender", "procedural_abuse", 0.0, 1.0),
    ]


def test_a_tender_without_data_has_no_score_rather_than_0(database: Engine) -> None:
    load_recorded_notices(database)

    assert scores(database, COMPUTERS) == [
        ("tender", "composite", None, 0.0),
        ("tender", "procedural_abuse", None, 0.0),
    ]
    # Every Tender with a Lot is scored, and the families without an indicator have no row.
    assert rows(
        database,
        "select family, count(*), count(score) from risk_score group by family"
        ' order by family collate "C"',
    ) == [("composite", 4, 0), ("procedural_abuse", 4, 0)]


def test_lots_without_a_tender_count_for_no_risk_score(database: Engine) -> None:
    contracts.load(database)

    assert rows(database, "select count(*) from indicator_result") != [(0,)]
    assert rows(database, "select count(*) from risk_score") == [(0,)]


def test_a_tender_whose_lots_the_indicator_does_not_apply_to_gets_no_risk_score(
    database: Engine,
) -> None:
    def negotiated(record: dict[str, Any]) -> None:
        record["ProcedureType"] = "ProcedureForTalkingWithoutPreviousAnnouncement"

    records.load(database, [changed(RECORDING.notice("21618/2026"), negotiated)])

    assert rows(database, "select count(*) from risk_score") == [(0,)]


def test_only_tenders_get_risk_scores_from_lots(database: Engine) -> None:
    load_recorded_notices(database)
    contracts.load(database, relabelled(case("sole-trader"), "21618/2026"), case("several-lots"))

    assert rows(database, "select distinct subject_type from risk_score") == [("tender",)]


def test_a_score_names_its_weights_version_and_run(database: Engine) -> None:
    load_recorded_notices(database)
    run_id = pipeline.run(database)

    assert rows(database, "select distinct weights_version, run_id from risk_score") == [
        (1, run_id)
    ]
