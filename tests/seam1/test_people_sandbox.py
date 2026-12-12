"""The Institutional sandbox: the synthetic world of people and the Connected Supplier
indicator found on it. No database: the world is built in memory from a fixed seed."""

import pytest

from pipeline.sandbox.links import (
    MAX_TIES,
    TIE_WEIGHTS,
    ConnectedSupplier,
    connected_suppliers,
    namesakes,
    tender_connections,
)
from pipeline.sandbox.world import COVER_BIDS, PLANTED, World, build_world, is_valid_embg


@pytest.fixture(scope="module")
def world() -> World:
    return build_world()


@pytest.fixture(scope="module")
def found(world: World) -> dict[tuple[str, str], ConnectedSupplier]:
    return {(c.buyer_id, c.supplier_id): c for c in connected_suppliers(world)}


def test_the_same_seed_gives_the_same_world() -> None:
    first, second = build_world(), build_world()
    assert [(p.name, p.embg) for p in first.persons] == [(p.name, p.embg) for p in second.persons]
    assert first.ties == second.ties


def test_no_synthetic_id_number_could_be_a_real_one(world: World) -> None:
    assert all(len(p.embg) == 13 and p.embg.isdigit() for p in world.persons)
    assert not any(is_valid_embg(p.embg) for p in world.persons)
    assert len({p.embg for p in world.persons}) == len(world.persons)


def test_a_valid_check_digit_is_recognised() -> None:
    # The layout's own worked example: 0101006500006
    assert is_valid_embg("0101006500006")


@pytest.mark.parametrize(
    ("case", "ties", "strength"),
    [
        ("spouse", ("spouse",), 1.0),
        ("parent", ("parent",), 0.9),
        ("same_address", ("same_address",), 0.7),
        ("two_ties", ("sibling", "spouse"), 0.85),
        ("same_person", (), 1.0),
        ("faculty_class", ("faculty_class",), 0.35),
    ],
)
def test_every_planted_tie_is_found_on_its_pair(
    found: dict[tuple[str, str], ConnectedSupplier],
    case: str,
    ties: tuple[str, ...],
    strength: float,
) -> None:
    indicator = found[PLANTED[case]]
    best = indicator.paths[0]
    assert best.ties == ties
    assert best.strength == pytest.approx(strength)
    assert indicator.strength >= strength


def test_the_spouse_case_ranks_first_with_its_share_of_contracts(
    world: World, found: dict[tuple[str, str], ConnectedSupplier]
) -> None:
    first = connected_suppliers(world)[0]
    assert first.strength == 1.0
    spouse = found[PLANTED["spouse"]]
    assert (spouse.contracts, spouse.buyer_contracts) == (9, 12)
    assert spouse.level == "high"


def test_a_faculty_classmate_is_a_weaker_lead_than_family(
    found: dict[tuple[str, str], ConnectedSupplier],
) -> None:
    assert found[PLANTED["faculty_class"]].level == "medium"
    assert found[PLANTED["faculty_class"]].strength < found[PLANTED["parent"]].strength


def test_a_tie_with_no_award_between_the_sides_is_no_indicator(
    world: World, found: dict[tuple[str, str], ConnectedSupplier]
) -> None:
    buyer, supplier = PLANTED["no_award"]
    assert not any(a.buyer_id == buyer and a.supplier_id == supplier for a in world.awards)
    assert PLANTED["no_award"] not in found


def test_two_people_who_only_share_a_name_are_namesakes_not_one_person(
    world: World, found: dict[tuple[str, str], ConnectedSupplier]
) -> None:
    [namesake] = [n for n in namesakes(world) if (n.buyer_id, n.supplier_id) == PLANTED["namesake"]]
    assert namesake.buyer_person_id != namesake.supplier_person_id
    indicator = found.get(PLANTED["namesake"])
    # Any indicator on that pair rests on some other tie, never on the shared name.
    assert indicator is None or all(
        {namesake.buyer_person_id, namesake.supplier_person_id} != {p.persons[0], p.persons[-1]}
        or p.ties
        for p in indicator.paths
    )


def test_every_path_runs_from_the_buyer_to_the_supplier_over_real_ties(
    world: World, found: dict[tuple[str, str], ConnectedSupplier]
) -> None:
    staff: dict[str, set[str]] = {}
    for role in world.roles:
        staff.setdefault(role.organisation_id, set()).add(role.person_id)
    ties = {(t.a, t.b, t.kind) for t in world.ties} | {(t.b, t.a, t.kind) for t in world.ties}
    for (buyer, supplier), indicator in found.items():
        assert 0 < indicator.strength <= 1
        for path in indicator.paths:
            assert path.persons[0] in staff[buyer]
            assert path.persons[-1] in staff[supplier]
            assert len(path.ties) == len(path.persons) - 1 <= MAX_TIES
            for a, b, kind in zip(path.persons, path.persons[1:], path.ties, strict=False):
                assert (a, b, kind) in ties
            expected = 1.0
            for kind in path.ties:
                expected *= TIE_WEIGHTS[kind]
            assert path.strength == pytest.approx(expected, abs=1e-4)


def test_every_tender_the_planted_supplier_won_shows_its_tie_to_the_buyer(world: World) -> None:
    connections = tender_connections(world)
    buyer, supplier = PLANTED["spouse"]
    won = [t for t in world.tenders if t.buyer_id == buyer and t.winner_id == supplier]
    assert len(won) == 9
    for tender in won:
        [first, *_] = connections[tender.id]
        assert (first.kind, first.from_id, first.to_id) == ("buyer_bidder", buyer, supplier)
        assert first.paths[0].ties == ("spouse",)


def test_cover_bidders_are_connected_to_each_other_in_the_tenders_they_share(
    world: World,
) -> None:
    connections = tender_connections(world)
    buyer, winner, cover = COVER_BIDS
    shared = [t for t in world.tenders if t.buyer_id == buyer and t.winner_id == winner]
    assert shared
    for tender in shared:
        assert cover in tender.bidders
        [between] = [c for c in connections[tender.id] if {c.from_id, c.to_id} == {winner, cover}]
        assert between.kind == "bidders"
        assert between.paths[0].ties == ("sibling",)


def test_the_supplier_with_no_award_never_bids_at_that_buyer(world: World) -> None:
    buyer, supplier = PLANTED["no_award"]
    assert not any(t.buyer_id == buyer and supplier in t.bidders for t in world.tenders)


def test_every_tender_has_its_winner_among_its_bidders_and_a_synthetic_number(
    world: World,
) -> None:
    for tender in world.tenders:
        assert tender.bidders[0] == tender.winner_id
        assert len(set(tender.bidders)) == len(tender.bidders)
        assert tender.number.startswith("СИН-")
    assert [t.published for t in world.tenders] == sorted(t.published for t in world.tenders)
