"""The Institutional sandbox: the synthetic network of people around Buyers and Suppliers.

Everything this route returns is made up (pipeline/sandbox): no institution, company or
person in it is real, and none of it touches the database. It shows what the Institutional
View could do with registry data only oversight institutions may read: who works where, who
is whose relative, who lives together and who studied together, and the Buyer–Supplier
pairs with Awards whose people are joined by those ties. The risk sits on the pair, never on
a person (ADR-0001).
"""

from datetime import date
from functools import cache

from fastapi import APIRouter
from pydantic import BaseModel

from api import paths
from pipeline.sandbox import links
from pipeline.sandbox.world import default_world

router = APIRouter(prefix=f"{paths.API}/sandbox")


class SandboxSchool(BaseModel):
    name: str
    year: int  # Year of graduation


class SandboxPerson(BaseModel):
    id: str
    name: str
    sex: str  # "f" or "m"
    birth_year: int
    embg: str  # Synthetic: its check digit is deliberately wrong
    person_key: str  # The keyed hash that joins records across registries
    city: str
    address: str
    school: SandboxSchool | None
    faculty: SandboxSchool | None


class SandboxOrganisation(BaseModel):
    id: str
    name: str
    kind: str  # "buyer" or "supplier"
    city: str
    sector: str | None  # Suppliers only, e.g. "roads"


class SandboxRole(BaseModel):
    person_id: str
    organisation_id: str
    role: str
    source: str  # The registry the record would come from


class SandboxTie(BaseModel):
    """A tie between two people; for `parent`, `a` is the parent of `b`."""

    a: str
    b: str
    kind: str
    weight: float
    detail: str | None  # The shared address, or school or faculty and year
    source: str


class SandboxAward(BaseModel):
    buyer_id: str
    supplier_id: str
    contracts: int
    value_without_vat: float


class SandboxPath(BaseModel):
    persons: list[str]  # From the Buyer's side to the Supplier's side
    ties: list[str]  # One fewer than the persons; none when one person is on both sides
    strength: float


class SandboxConnection(BaseModel):
    """Two parties of a Tender whose people are joined by a path of ties: the Buyer and a
    Bidder, or two Bidders. For review, never a verdict."""

    kind: str  # "buyer_bidder" or "bidders"
    from_id: str  # The Buyer, or the first Bidder
    to_id: str
    strength: float
    level: str
    paths: list[SandboxPath]


class SandboxTender(BaseModel):
    id: str
    number: str  # "СИН-…": synthetic, never a real notice number
    subject: str
    buyer_id: str
    bidders: list[str]  # The winner first
    winner_id: str
    value_without_vat: float
    published: date
    connections: list[SandboxConnection]  # The strongest first; empty when none


class SandboxIndicator(BaseModel):
    """Connected Supplier: a Buyer–Supplier pair with Awards and a path of ties between
    their people, for review."""

    buyer_id: str
    supplier_id: str
    strength: float  # 0 to 1: how close the closest people on the two sides are
    level: str  # "high", "medium" or "low"
    contracts: int
    buyer_contracts: int
    share: float  # The pair's share of the Buyer's Contracts
    paths: list[SandboxPath]


class SandboxNamesake(BaseModel):
    name: str
    buyer_id: str
    supplier_id: str
    buyer_person_id: str
    supplier_person_id: str


class SandboxNetwork(BaseModel):
    synthetic: bool  # Always true: nothing here is real
    tie_weights: dict[str, float]
    max_ties: int
    organisations: list[SandboxOrganisation]
    persons: list[SandboxPerson]
    roles: list[SandboxRole]
    ties: list[SandboxTie]
    awards: list[SandboxAward]
    tenders: list[SandboxTender]
    indicators: list[SandboxIndicator]
    namesakes: list[SandboxNamesake]


@router.get("/network")
def network() -> SandboxNetwork:
    """The synthetic world: its Buyers, Suppliers, people, roles, ties between people and
    Awards, with the Connected Supplier indicators found on it and the namesakes that
    matching on names alone would have joined."""
    return _network()


@cache
def _network() -> SandboxNetwork:
    world = default_world()
    connections = links.tender_connections(world)
    return SandboxNetwork(
        synthetic=True,
        tie_weights=links.TIE_WEIGHTS,
        max_ties=links.MAX_TIES,
        organisations=[SandboxOrganisation(**vars(o)) for o in world.organisations],
        persons=[
            SandboxPerson(
                id=p.id,
                name=p.name,
                sex=p.sex,
                birth_year=p.birth_year,
                embg=p.embg,
                person_key=p.person_key,
                city=p.city,
                address=p.address,
                school=SandboxSchool(**vars(p.school)) if p.school else None,
                faculty=SandboxSchool(**vars(p.faculty)) if p.faculty else None,
            )
            for p in world.persons
        ],
        roles=[
            SandboxRole(
                person_id=r.person_id,
                organisation_id=r.organisation_id,
                role=r.role,
                source=r.source,
            )
            for r in world.roles
        ],
        ties=[
            SandboxTie(
                a=t.a,
                b=t.b,
                kind=t.kind,
                weight=links.TIE_WEIGHTS[t.kind],
                detail=t.detail,
                source=t.source,
            )
            for t in world.ties
        ],
        awards=[SandboxAward(**vars(a)) for a in world.awards],
        tenders=[
            SandboxTender(
                id=t.id,
                number=t.number,
                subject=t.subject,
                buyer_id=t.buyer_id,
                bidders=list(t.bidders),
                winner_id=t.winner_id,
                value_without_vat=t.value_without_vat,
                published=date.fromisoformat(t.published),
                connections=[
                    SandboxConnection(
                        kind=c.kind,
                        from_id=c.from_id,
                        to_id=c.to_id,
                        strength=c.strength,
                        level=c.level,
                        paths=[
                            SandboxPath(
                                persons=list(p.persons), ties=list(p.ties), strength=p.strength
                            )
                            for p in c.paths
                        ],
                    )
                    for c in connections[t.id]
                ],
            )
            for t in world.tenders
        ],
        indicators=[
            SandboxIndicator(
                buyer_id=c.buyer_id,
                supplier_id=c.supplier_id,
                strength=c.strength,
                level=c.level,
                contracts=c.contracts,
                buyer_contracts=c.buyer_contracts,
                share=round(c.share, 4),
                paths=[
                    SandboxPath(persons=list(p.persons), ties=list(p.ties), strength=p.strength)
                    for p in c.paths
                ],
            )
            for c in links.connected_suppliers(world)
        ],
        namesakes=[SandboxNamesake(**vars(n)) for n in links.namesakes(world)],
    )
