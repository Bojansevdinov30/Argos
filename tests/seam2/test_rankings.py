"""Seam 2, the ranked lists: the Tenders, Buyers and Suppliers with the highest Risk Scores,
each with every Risk Score and the Risk Indicator results that explain it.

The tests of what a list shows fill the database the way production does: recorded records
through the pipeline (see test_tender_risk.py and test_pair_and_annex_risk.py for their
stand-ins). The tests of the order and of paging need ties and more subjects than the
recordings give: they write the results by hand and score them with the pipeline's own
scorer (tests/support/rankings.py). The family sort, and the Supplier that could be a
natural person, need Risk Score rows this catalogue's scorer never leaves: those tests write
them directly.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
import time_machine
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from pipeline.catalogue import State
from tests.support import annexes, contracts, records
from tests.support.annexes import annexing
from tests.support.backfill_windows import SIX_WEEKS, fetched_completely
from tests.support.contracts import (
    in_tenders,
    relabelled,
    undivided_with_one_offer,
    without_a_number,
)
from tests.support.databases import rows
from tests.support.portal import load_recorded_notices
from tests.support.rankings import (
    add_buyers,
    add_supplier,
    lot,
    pair,
    score,
    write_scores,
)
from tests.support.records import changed
from tests.support.risk import FAMILIES, NO_FAMILY_DATA
from tests.support.wording import verdict_words

FETCHED_AT = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)
X_RAY_SUPPLIES = "51f7a0fc-6be6-469e-9511-41d740d9df76"  # 21617/2026, Lots 1 to 5
COMPUTERS = "04032da8-b939-4932-b8e7-c92c4c9e93fc"  # 21618/2026, undivided
SUPPLIER = "5774969"  # another-spelling's Supplier
SINGLE_OFFER_NAME = {"mk": "Само една понуда", "en": "Single offer", "sq": None}
ANNEX_NAME = {
    "mk": "Големо зголемување на вредноста со анекси",
    "en": "Large Annex value increase",
    "sq": None,
}
PAIR_NAME = {
    "mk": "Ист единствен понудувач кај ист договорен орган",
    "en": "Repeated single Bidder at one Buyer",
    "sq": None,
}
NOTHING = {"results": [], "has_more": False}
T: State = "triggered"
N: State = "not_triggered"
D: State = "no_data"


def load(engine: Engine, *exchanges: Any) -> None:
    with time_machine.travel(FETCHED_AT, tick=False):
        records.load(engine, exchanges)


def recorded_tenders(engine: Engine) -> None:
    with time_machine.travel(FETCHED_AT, tick=False):
        load_recorded_notices(engine)


def latest_run(engine: Engine) -> int:
    [(run_id,)] = rows(engine, "select max(id) from pipeline_run")
    assert isinstance(run_id, int)
    return run_id


def scores(composite: tuple[float, Any], **families: tuple[float, Any]) -> dict[str, Any]:
    """Risk Scores as the API gives them, the families not named without data."""
    return {
        "families": [
            {"family": family, "score": families[family][0], "coverage": families[family][1]}
            if family in families
            else {"family": family, **NO_FAMILY_DATA}
            for family in FAMILIES
        ],
        "composite": {"score": composite[0], "coverage": composite[1]},
    }


def ids(response: Any) -> list[str]:
    assert response.status_code == 200, response.text
    return [row["subject"]["id"] for row in response.json()["results"]]


def test_tenders_are_ranked_with_every_risk_score_and_the_results_that_explain_them(
    database: Engine, signed_in: TestClient
) -> None:
    recorded_tenders(database)
    load(database, *(relabelled(r, "21617/2026") for r in contracts.recorded_contracts()))
    [(subject, buyer_id, buyer_name)] = rows(
        database,
        "select t.subject, b.id, b.name from tender t join buyer b on b.id = t.buyer_id"
        " where t.id = :id",
        id=X_RAY_SUPPLIES,
    )

    response = signed_in.get("/api/rankings/tenders")

    # Lots 1-3 triggered, 4 and 5 without a Contract record; both Contracts without data for
    # large_annex_increase. The other recorded Tenders have no data: no score, not listed.
    assert response.status_code == 200
    assert response.json() == {
        "results": [
            {
                "subject": {
                    "id": X_RAY_SUPPLIES,
                    "notice_number": "21617/2026",
                    "subject": subject,
                    "buyer": {"id": buyer_id, "name": buyer_name},
                },
                "risk_scores": {
                    **scores(
                        (100.0, pytest.approx(0.3 / 5)),
                        procedural_abuse=(100.0, pytest.approx(0.3)),
                    ),
                    "weights_version": 1,
                    "run_id": latest_run(database),
                },
                "indicators": [
                    {
                        "indicator_id": "single_offer",
                        "indicator_name": SINGLE_OFFER_NAME,
                        "family": "procedural_abuse",
                        "level": "lot",
                        "triggered": 3,
                        "not_triggered": 0,
                        "no_data": 2,
                    },
                    {
                        "indicator_id": "large_annex_increase",
                        "indicator_name": ANNEX_NAME,
                        "family": "procedural_abuse",
                        "level": "contract",
                        "triggered": 0,
                        "not_triggered": 0,
                        "no_data": 2,
                    },
                ],
            }
        ],
        "has_more": False,
    }


@pytest.fixture
def repeated_pair(database: Engine) -> Engine:
    """One Buyer and Supplier with single-offer Contracts in three Tenders."""
    fetched_completely(database, "contracts", *SIX_WEEKS)
    load(database, *in_tenders(undivided_with_one_offer(), 3))
    return database


def test_buyers_are_ranked_by_the_results_of_their_pairs(
    repeated_pair: Engine, signed_in: TestClient
) -> None:
    [(buyer_id, name, city)] = rows(
        repeated_pair,
        "select distinct b.id, b.name, b.city from contract c join buyer b on b.id = c.buyer_id",
    )

    response = signed_in.get("/api/rankings/buyers")

    assert response.status_code == 200
    [row] = response.json()["results"]
    assert row["subject"] == {"id": buyer_id, "name": name, "city": city}
    assert row["risk_scores"]["composite"] == {"score": 100.0, "coverage": pytest.approx(0.2)}
    assert row["indicators"] == [
        {
            "indicator_id": "repeated_single_bidder",
            "indicator_name": PAIR_NAME,
            "family": "connected_supplier",
            "level": "buyer_supplier_pair",
            "triggered": 1,
            "not_triggered": 0,
            "no_data": 0,
        }
    ]


def test_suppliers_are_ranked_with_their_embs(repeated_pair: Engine, signed_in: TestClient) -> None:
    [(name, city)] = rows(
        repeated_pair, "select name, city from supplier where id = :id", id=SUPPLIER
    )

    response = signed_in.get("/api/rankings/suppliers")

    assert response.status_code == 200
    [row] = response.json()["results"]
    assert row["subject"] == {
        "id": SUPPLIER,
        "embs": SUPPLIER,
        "name": name,
        "city": city,
        "is_sole_trader": False,
        "is_foreign": False,
    }
    assert row["risk_scores"]["composite"] == {"score": 100.0, "coverage": pytest.approx(0.2)}
    assert [(i["indicator_id"], i["triggered"]) for i in row["indicators"]] == [
        ("repeated_single_bidder", 1)
    ]


def test_the_order_is_by_score_then_triggered_results_then_coverage_then_id(
    database: Engine, signed_in: TestClient
) -> None:
    # The last three tie on everything but their ids, which sort byte-wise: "B" before "a".
    add_buyers(database, "two", "one", "a-tie", "B-tie", "b-tie", "zero")
    add_supplier(database, "1000001")
    add_supplier(database, "1000002")
    score(
        database,
        # Score 100, two triggered pairs, coverage 1/2 (two pairs without data).
        pair("two", "1000001", T),
        pair("two", "1000002", T),
        pair("two", "1000003", D),
        pair("two", "1000004", D),
        # Score 100, one triggered pair, coverage 1: after "two", though better covered.
        pair("one", "1000001", T),
        # Score 100, one triggered pair, coverage 1/2.
        *(
            r
            for b in ("a-tie", "B-tie", "b-tie")
            for r in (pair(b, "1000001", T), pair(b, "1000003", D))
        ),
        # Score 0: its one pair not triggered.
        pair("zero", "1000001", N),
    )

    response = signed_in.get("/api/rankings/buyers")

    assert ids(response) == ["two", "one", "B-tie", "a-tie", "b-tie", "zero"]
    assert [row["risk_scores"]["composite"] for row in response.json()["results"]] == [
        {"score": 100.0, "coverage": pytest.approx(0.1)},
        {"score": 100.0, "coverage": pytest.approx(0.2)},
        *[{"score": 100.0, "coverage": pytest.approx(0.1)}] * 3,
        {"score": 0.0, "coverage": pytest.approx(0.2)},
    ]


def test_a_higher_score_comes_before_more_triggered_results(
    database: Engine, signed_in: TestClient
) -> None:
    recorded_tenders(database)
    score(
        database,
        # Score 50: three of its six Lots triggered.
        *(lot(X_RAY_SUPPLIES, n, T if n <= 3 else N) for n in range(1, 7)),
        # Score 100: its one Lot triggered.
        lot(COMPUTERS, 1, T),
    )

    response = signed_in.get("/api/rankings/tenders")

    assert ids(response) == [COMPUTERS, X_RAY_SUPPLIES]
    assert [row["indicators"][0]["triggered"] for row in response.json()["results"]] == [1, 3]


def test_subjects_without_a_score_are_left_out(database: Engine, signed_in: TestClient) -> None:
    # One Buyer with a pair without data, one without any result: both score null, not 0.
    add_buyers(database, "no-data", "no-results")
    score(database, pair("no-data", "1000001", D))

    assert signed_in.get("/api/rankings/buyers").json() == NOTHING
    assert rows(
        database,
        "select subject_id, score from risk_score where subject_type = 'buyer'"
        " and family = 'composite' order by subject_id collate \"C\"",
    ) == [("no-data", None), ("no-results", None)]


def test_a_tender_counts_only_the_results_of_its_lots_and_contracts(
    database: Engine, signed_in: TestClient
) -> None:
    # Notice 21618/2026 with one Contract, whose Annex raised its value by 20%: its Lot and
    # its Contract triggered. The Contract's pair has no data yet, and the Tender's page
    # shows that result; it is about the pair, and counts for its Buyer and Supplier only.
    record = relabelled(contracts.case("sole-trader"), "21618/2026")
    fetched_completely(database, "contracts", *SIX_WEEKS)
    recorded_tenders(database)
    load(database, record, annexing(annexes.case("duration-with-dates"), record))
    page = signed_in.get(f"/api/tenders/{COMPUTERS}").json()
    assert [result["indicator_id"] for result in page["pair_results"]] == ["repeated_single_bidder"]

    response = signed_in.get("/api/rankings/tenders")

    [row] = response.json()["results"]
    assert row["subject"]["id"] == COMPUTERS
    assert [
        (i["indicator_id"], i["triggered"], i["not_triggered"], i["no_data"])
        for i in row["indicators"]
    ] == [("single_offer", 1, 0, 0), ("large_annex_increase", 1, 0, 0)]


def test_pair_results_do_not_count_for_a_tender(database: Engine, signed_in: TestClient) -> None:
    recorded_tenders(database)
    [(buyer_id,)] = rows(database, "select buyer_id from tender where id = :id", id=X_RAY_SUPPLIES)
    [(other,)] = rows(
        database,
        'select id::text from tender where buyer_id <> :buyer order by id::text collate "C"'
        " limit 1",
        buyer=buyer_id,
    )
    add_supplier(database, "1000001")
    score(
        database,
        # One Lot triggered at each. 21617/2026 also has Lots without data (its recorded five
        # and twenty more), so the other Tender is better covered and comes first, unless
        # the pair of 21617/2026's Buyer counted for the Tender.
        lot(X_RAY_SUPPLIES, 6, T),
        *(lot(X_RAY_SUPPLIES, n, D) for n in range(7, 27)),
        lot(other, 99, T),
        pair(buyer_id, "1000001", T),
    )

    response = signed_in.get("/api/rankings/tenders")

    assert ids(response) == [other, X_RAY_SUPPLIES]
    assert [
        [i["indicator_id"] for i in row["indicators"]] for row in response.json()["results"]
    ] == [["single_offer"], ["single_offer"]]


def test_a_family_sort_ranks_by_that_familys_score_and_coverage(
    database: Engine, signed_in: TestClient
) -> None:
    add_buyers(database, "a", "b", "c")
    write_scores(
        database,
        "buyer",
        "a",
        {"composite": (60, 0.4), "connected_supplier": (20, 1), "procedural_abuse": (100, 1)},
    )
    write_scores(database, "buyer", "b", {"composite": (50, 0.1), "connected_supplier": (50, 0.8)})
    write_scores(database, "buyer", "c", {"composite": (50, 0.9), "connected_supplier": (50, 0.2)})

    by_composite = signed_in.get("/api/rankings/buyers")
    by_family = signed_in.get("/api/rankings/buyers", params={"sort": "connected_supplier"})
    by_empty_family = signed_in.get("/api/rankings/buyers", params={"sort": "collusion"})

    assert ids(by_composite) == ["a", "c", "b"]
    assert ids(by_family) == ["b", "c", "a"]
    assert by_empty_family.json() == NOTHING
    a = by_family.json()["results"][2]["risk_scores"]
    assert {key: a[key] for key in ("families", "composite")} == scores(
        (60.0, 0.4), connected_supplier=(20.0, 1.0), procedural_abuse=(100.0, 1.0)
    )


def test_a_list_is_paged_by_limit_and_offset(database: Engine, signed_in: TestClient) -> None:
    add_buyers(database, "a", "b", "c")
    score(database, *(pair(b, "1000001", T) for b in ("a", "b", "c")))

    first = signed_in.get("/api/rankings/buyers", params={"limit": 2}).json()
    second = signed_in.get("/api/rankings/buyers", params={"limit": 2, "offset": 2}).json()
    middle = signed_in.get("/api/rankings/buyers", params={"limit": 1, "offset": 1}).json()
    beyond = signed_in.get("/api/rankings/buyers", params={"offset": 3}).json()

    assert ([r["subject"]["id"] for r in first["results"]], first["has_more"]) == (["a", "b"], True)
    assert ([r["subject"]["id"] for r in second["results"]], second["has_more"]) == (["c"], False)
    assert ([r["subject"]["id"] for r in middle["results"]], middle["has_more"]) == (["b"], True)
    assert beyond == NOTHING


def test_a_page_holds_50_by_default_and_at_most_100(
    database: Engine, signed_in: TestClient
) -> None:
    buyers = [f"buyer-{number:03}" for number in range(51)]
    add_buyers(database, *buyers)
    score(database, *(pair(b, "1000001", T) for b in buyers))

    default = signed_in.get("/api/rankings/buyers").json()
    largest = signed_in.get("/api/rankings/buyers", params={"limit": 100}).json()

    assert (len(default["results"]), default["has_more"]) == (50, True)
    assert (len(largest["results"]), largest["has_more"]) == (51, False)
    for params in ({"limit": 101}, {"limit": 0}, {"offset": -1}):
        assert signed_in.get("/api/rankings/buyers", params=params).status_code == 422


@pytest.mark.parametrize("kind", ["tenders", "buyers", "suppliers"])
def test_an_unknown_sort_is_refused(kind: str, signed_in: TestClient) -> None:
    for sort in ("value", "Composite", ""):
        response = signed_in.get(f"/api/rankings/{kind}", params={"sort": sort})
        assert response.status_code == 422, sort


def test_an_unknown_kind_of_list_is_not_found(signed_in: TestClient) -> None:
    assert signed_in.get("/api/rankings/lots").status_code == 404
    assert signed_in.get("/api/rankings").status_code == 404


def test_the_supplier_list_holds_no_party_that_could_be_a_natural_person(
    database: Engine, signed_in: TestClient
) -> None:
    # A party keyed by its name, as one without an ЕМБС is: the pipeline gives it no pair
    # result and no Risk Score. Were a Risk Score row there, the list would still leave it out.
    fetched_completely(database, "contracts", *SIX_WEEKS)
    load(database, changed(undivided_with_one_offer(), without_a_number))
    [(party,)] = rows(database, "select supplier_id from contract")
    assert party.startswith("n-")
    # A Sole Trader keyed by its name may receive one.
    add_buyers(database, "buyer")
    add_supplier(database, "n-sole-trader", is_sole_trader=True)
    score(database, pair("buyer", "n-sole-trader", T))
    write_scores(
        database, "supplier", party, {"composite": (100, 1), "connected_supplier": (100, 1)}
    )

    response = signed_in.get("/api/rankings/suppliers")

    [row] = response.json()["results"]
    assert row["subject"]["id"] == "n-sole-trader"
    assert (row["subject"]["embs"], row["subject"]["is_sole_trader"]) == (None, True)


def test_the_lists_use_no_verdict_word(repeated_pair: Engine, signed_in: TestClient) -> None:
    recorded_tenders(repeated_pair)
    load(repeated_pair, *(relabelled(r, "21617/2026") for r in contracts.recorded_contracts()))

    responses = [
        signed_in.get(f"/api/rankings/{kind}") for kind in ("tenders", "buyers", "suppliers")
    ]

    assert all(response.json()["results"] for response in responses)
    for response in responses:
        assert verdict_words(response.text) == []
