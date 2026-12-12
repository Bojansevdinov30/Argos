"""The Connected Supplier indicator over people: Buyer–Supplier pairs with Awards whose
people are joined by a short path of ties.

On the Buyer's side are its head, procurement officer and evaluation committee; on the
Supplier's side its owners, directors, managers and employees. A path runs from one side to
the other over ties between people (parent, spouse, sibling, same address, same school or
faculty class), at most `MAX_TIES` long. One person on both sides is a path with no ties.

Each tie kind has a weight for how close it makes two people, and a path's strength is the
product of its weights: a spouse is 1.0, a sibling's spouse 0.85, a faculty classmate 0.35.
The pair's strength combines the best path between every two people on the two sides, so
that several independent paths add up but never pass 1. The strength ranks pairs for
review: it is a Risk Indicator on the Buyer–Supplier pair, never a verdict and never a score
on a person (ADR-0001). Records joined by a registry ID are Verified Links; two people who
only share a name are listed as namesakes, never joined.

This works on any such records. In the sandbox they are synthetic (see `world`).
"""

from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from pipeline.sandbox.world import BUYER_ROLES, SUPPLIER_ROLES, World

TIE_WEIGHTS = {
    "spouse": 1.0,
    "parent": 0.9,
    "sibling": 0.85,  # Above two parent ties through a shared parent (0.81)
    "same_address": 0.7,
    "faculty_class": 0.35,
    "school_class": 0.25,
}
MAX_TIES = 3
MIN_STRENGTH = 0.1  # Weaker paths (say, three classmate ties) are left out
MAX_PATHS = 4  # Paths shown per pair, strongest first

Level = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class Path:
    """People from the Buyer's side (first) to the Supplier's side (last), and the tie kinds
    between them: one fewer than the people."""

    persons: tuple[str, ...]
    ties: tuple[str, ...]
    strength: float


@dataclass(frozen=True)
class ConnectedSupplier:
    buyer_id: str
    supplier_id: str
    strength: float
    level: Level
    contracts: int
    buyer_contracts: int  # All the Buyer's Contracts, with every Supplier
    paths: tuple[Path, ...]

    @property
    def share(self) -> float:
        return self.contracts / self.buyer_contracts if self.buyer_contracts else 0.0


@dataclass(frozen=True)
class Namesake:
    """A person on the Buyer's side and one on the Supplier's side with the same name but
    different ID numbers: matching on names alone would have joined them."""

    name: str
    buyer_id: str
    supplier_id: str
    buyer_person_id: str
    supplier_person_id: str


def level_of(strength: float) -> Level:
    return "high" if strength >= 0.7 else "medium" if strength >= 0.3 else "low"


def _staff(world: World) -> dict[str, set[str]]:
    staff: dict[str, set[str]] = defaultdict(set)
    for role in world.roles:
        if role.role in BUYER_ROLES or role.role in SUPPLIER_ROLES:
            staff[role.organisation_id].add(role.person_id)
    return staff


def _neighbours(world: World) -> dict[str, list[tuple[str, str]]]:
    neighbours: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for tie in world.ties:
        if tie.kind in TIE_WEIGHTS:
            neighbours[tie.a].append((tie.b, tie.kind))
            neighbours[tie.b].append((tie.a, tie.kind))
    return neighbours


def _combined(paths: list[Path]) -> float:
    """Several independent paths add up, but never pass 1."""
    missing = 1.0
    for path in paths:
        missing *= 1 - path.strength
    return round(1 - missing, 4)


def connected_suppliers(world: World) -> list[ConnectedSupplier]:
    """Every Buyer–Supplier pair with Awards and a path of ties between their people, the
    strongest first, then the one with the larger share of the Buyer's Contracts."""
    staff = _staff(world)
    neighbours = _neighbours(world)
    buyer_contracts: dict[str, int] = defaultdict(int)
    for award in world.awards:
        buyer_contracts[award.buyer_id] += award.contracts

    found = []
    for award in world.awards:
        buyer_side = staff[award.buyer_id]
        supplier_side = staff[award.supplier_id]
        paths = _best_paths(buyer_side, supplier_side, neighbours)
        if not paths:
            continue
        strength = _combined(paths)
        found.append(
            ConnectedSupplier(
                buyer_id=award.buyer_id,
                supplier_id=award.supplier_id,
                strength=strength,
                level=level_of(strength),
                contracts=award.contracts,
                buyer_contracts=buyer_contracts[award.buyer_id],
                paths=tuple(paths[:MAX_PATHS]),
            )
        )
    return sorted(found, key=lambda c: (-c.strength, -c.share, c.buyer_id, c.supplier_id))


@dataclass(frozen=True)
class Connection:
    """Two parties of one Tender whose people are joined by a path of ties: its Buyer and a
    Bidder (`buyer_bidder`), or two of its Bidders (`bidders`)."""

    tender_id: str
    kind: Literal["buyer_bidder", "bidders"]
    from_id: str  # The Buyer, or the first Bidder
    to_id: str
    strength: float
    level: Level
    paths: tuple[Path, ...]


def tender_connections(world: World) -> dict[str, list[Connection]]:
    """For every Tender, its Buyer–Bidder and Bidder–Bidder pairs whose people are joined
    by at most `MAX_TIES` ties, the strongest first. Tenders with none map to []."""
    staff = _staff(world)
    neighbours = _neighbours(world)
    known: dict[tuple[str, str], list[Path]] = {}

    def paths_between(a: str, b: str) -> list[Path]:
        if (a, b) not in known:
            known[(a, b)] = _best_paths(staff[a], staff[b], neighbours)
        return known[(a, b)]

    found: dict[str, list[Connection]] = {}
    for tender in world.tenders:
        pairs: list[tuple[Literal["buyer_bidder", "bidders"], str, str]] = [
            ("buyer_bidder", tender.buyer_id, bidder) for bidder in tender.bidders
        ]
        pairs += [
            ("bidders", a, b) for i, a in enumerate(tender.bidders) for b in tender.bidders[i + 1 :]
        ]
        connections = []
        for kind, a, b in pairs:
            paths = paths_between(a, b)
            if paths:
                strength = _combined(paths)
                connections.append(
                    Connection(
                        tender.id,
                        kind,
                        a,
                        b,
                        strength,
                        level_of(strength),
                        tuple(paths[:MAX_PATHS]),
                    )
                )
        found[tender.id] = sorted(connections, key=lambda c: -c.strength)
    return found


def _best_paths(
    buyer_side: set[str],
    supplier_side: set[str],
    neighbours: dict[str, list[tuple[str, str]]],
) -> list[Path]:
    """The strongest path between every two people on the two sides, strongest first.

    A path may not pass through someone else on either side: then the shorter path from that
    person is the one that counts, and the longer one would only count it twice."""
    ends = buyer_side | supplier_side
    best: dict[tuple[str, str], Path] = {}

    def keep(path: Path) -> None:
        key = (path.persons[0], path.persons[-1])
        if path.strength >= MIN_STRENGTH and (
            key not in best or path.strength > best[key].strength
        ):
            best[key] = path

    for start in sorted(buyer_side):
        if start in supplier_side:
            keep(Path((start,), (), 1.0))
        stack: list[tuple[tuple[str, ...], tuple[str, ...], float]] = [((start,), (), 1.0)]
        while stack:
            persons, kinds, strength = stack.pop()
            if len(kinds) == MAX_TIES:
                continue
            for other, kind in neighbours.get(persons[-1], ()):
                if other in persons:
                    continue
                next_strength = strength * TIE_WEIGHTS[kind]
                if next_strength < MIN_STRENGTH:
                    continue
                path = (*persons, other), (*kinds, kind), next_strength
                if other in supplier_side:
                    keep(Path(path[0], path[1], round(next_strength, 4)))
                elif other not in ends:
                    stack.append(path)
    return sorted(best.values(), key=lambda p: (-p.strength, len(p.ties), p.persons))


def namesakes(world: World) -> list[Namesake]:
    """People with the same name on the two sides of a pair with Awards, who are two
    different people by their ID numbers."""
    persons = {p.id: p for p in world.persons}
    staff: dict[str, set[str]] = defaultdict(set)
    for role in world.roles:
        staff[role.organisation_id].add(role.person_id)
    found = []
    for award in world.awards:
        for b in sorted(staff[award.buyer_id]):
            for s in sorted(staff[award.supplier_id]):
                same_name = _name_key(persons[b].name) == _name_key(persons[s].name)
                if b != s and same_name and persons[b].embg != persons[s].embg:
                    found.append(Namesake(persons[b].name, award.buyer_id, award.supplier_id, b, s))
    return found


def _name_key(name: str) -> str:
    return " ".join(sorted(name.casefold().split()))
