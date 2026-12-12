"""The heterogeneous procurement graph the GNN learns from.

Nodes are Buyers, Suppliers and markets (CPV divisions). Edges, each with its own
features (the encoder adds them to each message and its attention, so an Award of one
small Contract and a relationship of forty Contracts don't weigh the same):

- awarded (Buyer -> Supplier, from Contracts): Contracts, value, single-offer share, the
  pair's share of the Buyer's spend and of the Supplier's income, span, Open share, Tenders.
- lost_bid (Buyer -> Supplier, from Bidder lists): the Buyer's Tenders the Supplier bid in
  and won no Lot of.
- direct_purchase (Buyer -> Supplier, from Direct Purchases): count and value.
- co_bid (Supplier <-> Supplier, from Bidder lists): shared Tenders, Jaccard, each side's
  share of wins between them, and the price gap on Lots where both Offers are known.
- joint_offer (Supplier <-> Supplier, from joint Offers): Contracts together.
- subcontracts (Supplier -> Supplier, from named subcontractors): Contracts.
- shared_address (Supplier <-> Supplier): group size, in groups of at most 10. Sole
  Traders are left out: their address may be a home.
- buys_in (Buyer -> market, from Tenders): share of the Buyer's Tenders, count.
- sells_in (Supplier -> market, from Contracts and bids): share of its Tenders, count.

Every directed type also has its reverse, `rev_<name>`, so messages flow both ways.

Node features carry no learned per-node ID, which keeps the model inductive: it scores a
Buyer or Supplier from what it does, not from who it is.

Out-of-sample scoring rebuilds the graph without the pairs being scored (`held_out`): their
Contracts, and their Supplier's part in those Tenders (bids, Offers, joint Offers), are
left out of every edge and every feature, so a held-out Award can't leak back through the
lost_bid, co_bid or market edges; so do Tenders all of whose Contracts are held out.
Direct Purchases stay: a purchase outside the Tender is separate evidence of the
relationship, and the evidence says so. A Supplier known only from held-out Contracts
keeps its city and address, as every scored Supplier has them; train.py makes that
uninformative by drawing negatives from the same held-out pairs.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Set
from dataclasses import dataclass
from datetime import date
from itertools import combinations

import numpy as np
import scipy.sparse as sp
import torch
from torch_geometric.data import HeteroData

from pipeline.gnn.data import Contract, Party, Procurement, TenderMarket

BUYER, SUPPLIER, MARKET = "buyer", "supplier", "market"

EdgeType = tuple[str, str, str]
Pair = tuple[str, str]  # (buyer_id, supplier_id)

AWARDED: EdgeType = (BUYER, "awarded", SUPPLIER)
LOST_BID: EdgeType = (BUYER, "lost_bid", SUPPLIER)
DIRECT_PURCHASE: EdgeType = (BUYER, "direct_purchase", SUPPLIER)
CO_BID: EdgeType = (SUPPLIER, "co_bid", SUPPLIER)
JOINT_OFFER: EdgeType = (SUPPLIER, "joint_offer", SUPPLIER)
SUBCONTRACTS: EdgeType = (SUPPLIER, "subcontracts", SUPPLIER)
SHARED_ADDRESS: EdgeType = (SUPPLIER, "shared_address", SUPPLIER)
BUYS_IN: EdgeType = (BUYER, "buys_in", MARKET)
SELLS_IN: EdgeType = (SUPPLIER, "sells_in", MARKET)

# Each edge type's features, in order. Their count is the encoder's edge_dim for it.
EDGE_FEATURES: dict[EdgeType, tuple[str, ...]] = {
    AWARDED: (
        "log_contracts",
        "log_value",
        "single_offer_share",
        "single_offer_known",
        "share_of_buyer_spend",
        "share_of_supplier_income",
        "log_span_days",
        "open_share",
        "log_tenders",
    ),
    LOST_BID: ("log_tenders",),
    DIRECT_PURCHASE: ("log_purchases", "log_value"),
    CO_BID: (
        "log_shared_tenders",
        "jaccard",
        "source_win_share",
        "target_win_share",
        "price_known",
        "log_price_ratio",
    ),
    JOINT_OFFER: ("log_contracts",),
    SUBCONTRACTS: ("log_contracts",),
    SHARED_ADDRESS: ("log_group_size",),
    BUYS_IN: ("share", "log_tenders"),
    SELLS_IN: ("share", "log_tenders"),
}
SYMMETRIC = frozenset({CO_BID, JOINT_OFFER, SHARED_ADDRESS})
# Edge-feature columns left unstandardised: co_bid's price ratio is clipped to ±3 already
# and is 0 where unknown, which standardising would turn into a large constant.
_UNSCALED: dict[EdgeType, tuple[int, ...]] = {CO_BID: (5,)}


def reverse(edge_type: EdgeType) -> EdgeType:
    source, name, target = edge_type
    return (target, f"rev_{name}", source)


EDGE_DIMS: dict[EdgeType, int] = {}
for _forward, _features in EDGE_FEATURES.items():
    EDGE_DIMS[_forward] = len(_features)
    if _forward not in SYMMETRIC:
        EDGE_DIMS[reverse(_forward)] = len(_features)
EDGE_TYPES: tuple[EdgeType, ...] = tuple(EDGE_DIMS)

PAIR_FEATURES = (
    "same_city",
    "log_direct_purchases",
    "log_lost_tenders",
    "market_overlap",
    "log_cobidders_among_buyer_suppliers",
)

# A shared address is evidence only in small groups: a business centre hosts dozens.
MAX_ADDRESS_GROUP = 10
MIN_ADDRESS_LENGTH = 8
MIN_CATEGORY_BUYERS = 5
_EMBS = re.compile(r"^\d{7}$")


@dataclass(frozen=True)
class Vocabulary:
    """What every fold's graph shares: the node order and the categorical codes."""

    buyer_ids: tuple[str, ...]
    supplier_ids: tuple[str, ...]
    markets: tuple[str, ...]
    categories: tuple[str, ...]
    buyer_index: dict[str, int]
    supplier_index: dict[str, int]
    market_index: dict[str, int]
    city_log_frequency: dict[str, float]
    city_codes: dict[str, int]


def vocabulary(data: Procurement) -> Vocabulary:
    markets = sorted(
        {c.market for c in data.contracts if c.market}
        | {t.market for t in data.tenders if t.market}
    )
    category_counts = Counter(b.category for b in data.buyers if b.category)
    categories = sorted(c for c, n in category_counts.items() if n >= MIN_CATEGORY_BUYERS)
    cities = Counter(
        _settlement(city)
        for city in [b.city for b in data.buyers] + [s.city for s in data.suppliers]
        if _settlement(city)
    )
    return Vocabulary(
        buyer_ids=tuple(b.id for b in data.buyers),
        supplier_ids=tuple(s.id for s in data.suppliers),
        markets=tuple(markets),
        categories=tuple(categories),
        buyer_index={b.id: i for i, b in enumerate(data.buyers)},
        supplier_index={s.id: i for i, s in enumerate(data.suppliers)},
        market_index={m: i for i, m in enumerate(markets)},
        city_log_frequency={c: math.log1p(n) for c, n in cities.items()},
        city_codes={c: i for i, c in enumerate(sorted(cities))},
    )


@dataclass(frozen=True)
class Graph:
    """One fold's graph, with what's needed to score any Buyer-Supplier pair on it."""

    data: HeteroData
    vocabulary: Vocabulary
    award_pairs: frozenset[Pair]
    _pair_lookup: "PairLookup"

    def pair_features(self, buyers: np.ndarray, suppliers: np.ndarray) -> torch.Tensor:
        """PAIR_FEATURES for each (buyers[i], suppliers[i]) node index pair."""
        return self._pair_lookup.features(buyers, suppliers)


def award_pairs(data: Procurement) -> list[Pair]:
    """Every Buyer-Supplier pair with a Contract, sorted."""
    return sorted({(c.buyer_id, c.supplier_id) for c in data.contracts})


def build_graph(
    data: Procurement, held_out: Set[Pair] = frozenset(), vocab: Vocabulary | None = None
) -> Graph:
    """The graph without the held-out pairs' Contracts or their Supplier's part in them."""
    vocab = vocab or vocabulary(data)
    contracts_by_id = {c.id: c for c in data.contracts}
    contracts = [c for c in data.contracts if (c.buyer_id, c.supplier_id) not in held_out]
    # (notice, supplier) of each held-out Award: the Supplier's whole part in that Tender goes.
    hidden = {
        (c.notice_number, c.supplier_id)
        for c in data.contracts
        if (c.buyer_id, c.supplier_id) in held_out
    }
    kept_ids = {c.id for c in contracts}
    # A held-out Contract's joint-Offer members and subcontractors go with it; its Bidder
    # list stays (other Bidders lost that Tender), but without the held-out Supplier.
    parties = [
        p
        for p in data.parties
        if p.contract_id in contracts_by_id
        and (p.role == "bidder" or p.contract_id in kept_ids)
        and (contracts_by_id[p.contract_id].notice_number, p.supplier_id) not in hidden
    ]
    offers = [
        o
        for o in data.offers
        if o.contract_id in contracts_by_id
        and (contracts_by_id[o.contract_id].notice_number, o.supplier_id) not in hidden
    ]

    kept_notices = {c.notice_number for c in contracts}
    gone = {c.notice_number for c in data.contracts} - kept_notices
    tenders = [t for t in data.tenders if t.notice_number not in gone]

    notice_buyer = {c.notice_number: c.buyer_id for c in data.contracts}
    notice_market = {c.notice_number: c.market for c in data.contracts if c.market}
    notice_day: dict[str, date] = {}
    for c in data.contracts:
        if c.day and (c.notice_number not in notice_day or c.day < notice_day[c.notice_number]):
            notice_day[c.notice_number] = c.day

    winners: dict[str, set[str]] = defaultdict(set)
    for c in contracts:
        winners[c.notice_number].add(c.supplier_id)
    entered: dict[str, set[str]] = defaultdict(set)  # notice -> its Bidders and winners
    for notice, suppliers in winners.items():
        entered[notice] |= suppliers
    for p in parties:
        if p.role == "bidder":
            entered[contracts_by_id[p.contract_id].notice_number].add(p.supplier_id)

    edges: dict[EdgeType, tuple[list[int], list[int], list[list[float]]]] = {}
    bi, si, mi = vocab.buyer_index, vocab.supplier_index, vocab.market_index

    # awarded
    by_pair: dict[Pair, list[Contract]] = defaultdict(list)
    buyer_spend: dict[str, float] = defaultdict(float)
    supplier_income: dict[str, float] = defaultdict(float)
    for c in contracts:
        by_pair[(c.buyer_id, c.supplier_id)].append(c)
        buyer_spend[c.buyer_id] += c.value or 0.0
        supplier_income[c.supplier_id] += c.value or 0.0
    rows: list[tuple[str, str, list[float]]] = []
    for (b, s), cs in by_pair.items():
        value = sum(c.value or 0.0 for c in cs)
        known = sum(c.lots_with_offer_counts for c in cs)
        single = sum(c.single_offer_lots for c in cs)
        days = [c.day for c in cs if c.day]
        span = (max(days) - min(days)).days if days else 0
        rows.append(
            (
                b,
                s,
                [
                    math.log1p(len(cs)),
                    math.log1p(value),
                    single / known if known else 0.0,
                    1.0 if known else 0.0,
                    value / buyer_spend[b] if buyer_spend[b] else 0.0,
                    value / supplier_income[s] if supplier_income[s] else 0.0,
                    math.log1p(span),
                    sum(c.is_open for c in cs) / len(cs),
                    math.log1p(len({c.notice_number for c in cs})),
                ],
            )
        )
    edges[AWARDED] = _index(rows, bi, si)

    # lost_bid: a Bidder in a Buyer's Tender that won none of its Lots.
    lost: dict[Pair, set[str]] = defaultdict(set)
    for p in parties:
        notice = contracts_by_id[p.contract_id].notice_number
        if p.role == "bidder" and p.supplier_id not in winners.get(notice, ()):
            lost[(notice_buyer[notice], p.supplier_id)].add(notice)
    edges[LOST_BID] = _index([(b, s, [math.log1p(len(n))]) for (b, s), n in lost.items()], bi, si)

    # direct_purchase
    purchases: dict[Pair, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for d in data.direct_purchases:
        purchases[(d.buyer_id, d.supplier_id)][0] += 1
        purchases[(d.buyer_id, d.supplier_id)][1] += d.value or 0.0
    edges[DIRECT_PURCHASE] = _index(
        [(b, s, [math.log1p(n), math.log1p(v)]) for (b, s), (n, v) in purchases.items()], bi, si
    )

    # co_bid, with each side's wins and the price gap on Lots where both Offers are known.
    tenders_entered: Counter[str] = Counter()
    shared: Counter[tuple[str, str]] = Counter()
    wins_together: Counter[tuple[str, str]] = Counter()  # (a, b): Tenders together a won
    for notice, suppliers in entered.items():
        tenders_entered.update(suppliers)
        for a, b in combinations(sorted(suppliers), 2):
            shared[(a, b)] += 1
            wins_together[(a, b)] += a in winners.get(notice, ())
            wins_together[(b, a)] += b in winners.get(notice, ())
    lot_prices: dict[tuple[str, int], dict[str, float]] = defaultdict(dict)
    for o in offers:
        if o.price > 0:
            lot_prices[(o.contract_id, o.lot_number)][o.supplier_id] = o.price
    log_ratios: dict[tuple[str, str], list[float]] = defaultdict(list)
    for prices in lot_prices.values():
        for a, b in combinations(sorted(prices), 2):
            log_ratios[(a, b)].append(math.log(prices[a] / prices[b]))
    rows = []
    for (a, b), n in shared.items():
        jaccard = n / (tenders_entered[a] + tenders_entered[b] - n)
        ratios = log_ratios.get((a, b), [])
        ratio = max(-3.0, min(3.0, sum(ratios) / len(ratios))) if ratios else 0.0
        price_known = 1.0 if ratios else 0.0
        win_a, win_b = wins_together[(a, b)] / n, wins_together[(b, a)] / n
        rows.append((a, b, [math.log1p(n), jaccard, win_a, win_b, price_known, ratio]))
        rows.append((b, a, [math.log1p(n), jaccard, win_b, win_a, price_known, -ratio]))
    edges[CO_BID] = _index(rows, si, si)

    # joint_offer: the winner and the members of its joint Offer, each pair of them.
    members: dict[str, set[str]] = defaultdict(set)
    subcontractors: Counter[tuple[str, str]] = Counter()
    for p in parties:
        if p.contract_id not in kept_ids:
            continue
        winner = contracts_by_id[p.contract_id].supplier_id
        if p.role == "group_member" and p.supplier_id != winner:
            members[p.contract_id] |= {winner, p.supplier_id}
        elif p.role == "subcontractor" and p.supplier_id != winner:
            subcontractors[(winner, p.supplier_id)] += 1
    joint: Counter[tuple[str, str]] = Counter()
    for group in members.values():
        for a, b in combinations(sorted(group), 2):
            joint[(a, b)] += 1
    edges[JOINT_OFFER] = _index(
        [
            r
            for (a, b), n in joint.items()
            for r in ((a, b, [math.log1p(n)]), (b, a, [math.log1p(n)]))
        ],
        si,
        si,
    )
    edges[SUBCONTRACTS] = _index(
        [(a, b, [math.log1p(n)]) for (a, b), n in subcontractors.items()], si, si
    )

    # shared_address, Sole Traders left out.
    at_address: dict[str, list[str]] = defaultdict(list)
    for supplier in data.suppliers:
        street = _street(supplier.address)
        if not supplier.is_sole_trader and street:
            at_address[f"{street} {_settlement(supplier.city)}"].append(supplier.id)
    rows = []
    for address_group in at_address.values():
        if 2 <= len(address_group) <= MAX_ADDRESS_GROUP:
            for a, b in combinations(address_group, 2):
                size = [math.log1p(len(address_group))]
                rows += [(a, b, size), (b, a, size)]
    edges[SHARED_ADDRESS] = _index(rows, si, si)

    # buys_in: the markets of the Buyer's Tenders (all of them: tendering isn't pair evidence).
    buyer_markets: Counter[tuple[str, str]] = Counter()
    for t in tenders:
        if t.market:
            buyer_markets[(t.buyer_id, t.market)] += 1
    edges[BUYS_IN] = _index(_market_rows(buyer_markets), bi, mi)

    # sells_in: the markets of the Tenders the Supplier won or bid in.
    supplier_markets: Counter[tuple[str, str]] = Counter()
    for notice, suppliers in entered.items():
        market = notice_market.get(notice)
        if market:
            for s in suppliers:
                supplier_markets[(s, market)] += 1
    edges[SELLS_IN] = _index(_market_rows(supplier_markets), si, mi)

    # Node features.
    nb, ns = len(vocab.buyer_ids), len(vocab.supplier_ids)
    buyer_x = _buyer_features(data, vocab, contracts, parties, lost, tenders)
    first_seen = _first_seen(contracts, parties, contracts_by_id, data)
    supplier_x = _supplier_features(
        data, vocab, contracts, tenders_entered, winners, lost, shared, first_seen
    )

    hetero = HeteroData()
    hetero[BUYER].x = _standardise(buyer_x)
    hetero[SUPPLIER].x = _standardise(supplier_x)
    hetero[MARKET].x = torch.eye(max(len(vocab.markets), 1))
    for edge_type, (src, dst, attr) in edges.items():
        edge_index = torch.tensor([src, dst], dtype=torch.long).reshape(2, -1)
        edge_attr = _standardise(
            np.asarray(attr, dtype=np.float64).reshape(-1, EDGE_DIMS[edge_type]),
            keep=_UNSCALED.get(edge_type, ()),
        )
        hetero[edge_type].edge_index = edge_index
        hetero[edge_type].edge_attr = edge_attr
        if edge_type not in SYMMETRIC:
            hetero[reverse(edge_type)].edge_index = edge_index.flip(0)
            hetero[reverse(edge_type)].edge_attr = edge_attr

    award = edges[AWARDED]
    award_matrix = sp.csr_matrix((np.ones(len(award[0])), (award[0], award[1])), shape=(nb, ns))
    co = edges[CO_BID]
    co_matrix = sp.csr_matrix((np.ones(len(co[0])), (co[0], co[1])), shape=(ns, ns))
    lookup = PairLookup(
        buyer_city=np.array(
            [vocab.city_codes.get(_settlement(b.city), -1) for b in data.buyers], dtype=np.int64
        ),
        supplier_city=np.array(
            [vocab.city_codes.get(_settlement(s.city), -1) for s in data.suppliers],
            dtype=np.int64,
        ),
        direct=_pair_matrix({p: v[0] for p, v in purchases.items()}, vocab, nb, ns),
        lost=_pair_matrix({p: float(len(n)) for p, n in lost.items()}, vocab, nb, ns),
        buyer_markets=_market_profile(buyer_markets, bi, mi, nb, len(vocab.markets)),
        supplier_markets=_market_profile(supplier_markets, si, mi, ns, len(vocab.markets)),
        cobidders_among_suppliers=(award_matrix @ (co_matrix > 0).astype(np.float64)).tocsr(),
    )
    return Graph(
        data=hetero,
        vocabulary=vocab,
        award_pairs=frozenset(by_pair),
        _pair_lookup=lookup,
    )


@dataclass(frozen=True)
class PairLookup:
    buyer_city: np.ndarray
    supplier_city: np.ndarray
    direct: sp.csr_matrix
    lost: sp.csr_matrix
    buyer_markets: np.ndarray
    supplier_markets: np.ndarray
    cobidders_among_suppliers: sp.csr_matrix

    def features(self, buyers: np.ndarray, suppliers: np.ndarray) -> torch.Tensor:
        same_city = (self.buyer_city[buyers] == self.supplier_city[suppliers]) & (
            self.buyer_city[buyers] >= 0
        )
        overlap = np.einsum(
            "ij,ij->i", self.buyer_markets[buyers], self.supplier_markets[suppliers]
        )
        columns = [
            same_city.astype(np.float64),
            np.log1p(_take(self.direct, buyers, suppliers)),
            np.log1p(_take(self.lost, buyers, suppliers)),
            overlap,
            np.log1p(_take(self.cobidders_among_suppliers, buyers, suppliers)),
        ]
        return torch.tensor(np.stack(columns, axis=1), dtype=torch.float32)


def _take(matrix: sp.csr_matrix, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    if len(rows) == 0:
        return np.zeros(0)
    return np.asarray(matrix[rows, cols]).ravel()


def _pair_matrix(values: dict[Pair, float], vocab: Vocabulary, nb: int, ns: int) -> sp.csr_matrix:
    keys = [
        (vocab.buyer_index[b], vocab.supplier_index[s], v)
        for (b, s), v in values.items()
        if b in vocab.buyer_index and s in vocab.supplier_index
    ]
    if not keys:
        return sp.csr_matrix((nb, ns))
    r, c, v = zip(*keys, strict=True)
    return sp.csr_matrix((v, (r, c)), shape=(nb, ns))


def _market_profile(
    counts: Counter[tuple[str, str]], node_index: dict[str, int], mi: dict[str, int], n: int, m: int
) -> np.ndarray:
    """Each node's L2-normalised count of Tenders per market, for a cosine overlap."""
    profile = np.zeros((n, max(m, 1)))
    for (node, market), count in counts.items():
        if node in node_index and market in mi:
            profile[node_index[node], mi[market]] = count
    norms = np.linalg.norm(profile, axis=1, keepdims=True)
    return np.divide(profile, norms, out=np.zeros_like(profile), where=norms > 0)


def _market_rows(counts: Counter[tuple[str, str]]) -> list[tuple[str, str, list[float]]]:
    totals: Counter[str] = Counter()
    for (node, _), n in counts.items():
        totals[node] += n
    return [(node, m, [n / totals[node], math.log1p(n)]) for (node, m), n in counts.items()]


def _index(
    rows: Iterable[tuple[str, str, list[float]]], src: dict[str, int], dst: dict[str, int]
) -> tuple[list[int], list[int], list[list[float]]]:
    """Rows sorted for a deterministic edge order, keyed to node indices."""
    s, d, a = [], [], []
    for source, target, attr in sorted(rows, key=lambda r: (r[0], r[1])):
        if source in src and target in dst:
            s.append(src[source])
            d.append(dst[target])
            a.append(attr)
    return s, d, a


def _buyer_features(
    data: Procurement,
    vocab: Vocabulary,
    contracts: list[Contract],
    parties: list[Party],
    lost: dict[Pair, set[str]],
    tender_rows: list[TenderMarket],
) -> np.ndarray:
    n = len(vocab.buyer_ids)
    cats = {c: i for i, c in enumerate(vocab.categories)}
    width = len(cats) + 1
    x = np.zeros((n, width + 15))
    for i, buyer in enumerate(data.buyers):
        x[i, cats.get(buyer.category or "", len(cats))] = 1.0
        city = _settlement(buyer.city)
        x[i, width] = vocab.city_log_frequency.get(city, 0.0)
        x[i, width + 1] = 0.0 if city else 1.0
    contracts_n: Counter[str] = Counter()
    value: dict[str, float] = defaultdict(float)
    suppliers: dict[str, set[str]] = defaultdict(set)
    known: Counter[str] = Counter()
    single: Counter[str] = Counter()
    for c in contracts:
        contracts_n[c.buyer_id] += 1
        value[c.buyer_id] += c.value or 0.0
        suppliers[c.buyer_id].add(c.supplier_id)
        known[c.buyer_id] += c.lots_with_offer_counts
        single[c.buyer_id] += c.single_offer_lots
    tenders: Counter[str] = Counter()
    kinds: dict[str, Counter[str]] = defaultdict(Counter)
    for t in tender_rows:
        tenders[t.buyer_id] += 1
        kinds[t.buyer_id][t.contract_type or ""] += 1
    purchases: Counter[str] = Counter()
    purchase_suppliers: dict[str, set[str]] = defaultdict(set)
    for d in data.direct_purchases:
        purchases[d.buyer_id] += 1
        purchase_suppliers[d.buyer_id].add(d.supplier_id)
    contract_buyer = {c.id: c.buyer_id for c in data.contracts}
    bidders: dict[str, set[str]] = defaultdict(set)
    for p in parties:
        if p.role == "bidder" and p.contract_id in contract_buyer:
            bidders[contract_buyer[p.contract_id]].add(p.supplier_id)
    losers: dict[str, set[str]] = defaultdict(set)
    for b, s in lost:
        losers[b].add(s)
    for i, b in enumerate(vocab.buyer_ids):
        k = kinds[b]
        total = sum(k.values())
        x[i, width + 2 :] = [
            math.log1p(contracts_n[b]),
            math.log1p(value[b]),
            math.log1p(len(suppliers[b])),
            single[b] / known[b] if known[b] else 0.0,
            1.0 if known[b] else 0.0,
            math.log1p(tenders[b]),
            k["Goods"] / total if total else 0.0,
            k["Services"] / total if total else 0.0,
            k["Works"] / total if total else 0.0,
            math.log1p(purchases[b]),
            math.log1p(len(purchase_suppliers[b])),
            math.log1p(len(bidders[b])),
            math.log1p(len(losers[b])),
        ]
    return x


def _first_seen(
    contracts: list[Contract],
    parties: list[Party],
    contracts_by_id: dict[str, Contract],
    data: Procurement,
) -> dict[str, date]:
    seen: dict[str, date] = {}

    def see(supplier: str, day: date | None) -> None:
        if day and (supplier not in seen or day < seen[supplier]):
            seen[supplier] = day

    for c in contracts:
        see(c.supplier_id, c.day)
    for p in parties:
        see(p.supplier_id, contracts_by_id[p.contract_id].day)
    for d in data.direct_purchases:
        see(d.supplier_id, d.day)
    return seen


def _supplier_features(
    data: Procurement,
    vocab: Vocabulary,
    contracts: list[Contract],
    tenders_entered: Counter[str],
    winners: dict[str, set[str]],
    lost: dict[Pair, set[str]],
    shared: Counter[tuple[str, str]],
    first_seen: dict[str, date],
) -> np.ndarray:
    n = len(vocab.supplier_ids)
    x = np.zeros((n, 21))
    won: Counter[str] = Counter()
    value: dict[str, float] = defaultdict(float)
    buyers: dict[str, set[str]] = defaultdict(set)
    known: Counter[str] = Counter()
    single: Counter[str] = Counter()
    for c in contracts:
        won[c.supplier_id] += 1
        value[c.supplier_id] += c.value or 0.0
        buyers[c.supplier_id].add(c.buyer_id)
        known[c.supplier_id] += c.lots_with_offer_counts
        single[c.supplier_id] += c.single_offer_lots
    tenders_won: Counter[str] = Counter()
    for suppliers in winners.values():
        tenders_won.update(suppliers)
    lost_tenders: Counter[str] = Counter()
    for (_, s), notices in lost.items():
        lost_tenders[s] += len(notices)
    partners: Counter[str] = Counter()
    for a, b in shared:
        partners[a] += 1
        partners[b] += 1
    purchases: Counter[str] = Counter()
    purchase_buyers: dict[str, set[str]] = defaultdict(set)
    for d in data.direct_purchases:
        purchases[d.supplier_id] += 1
        purchase_buyers[d.supplier_id].add(d.buyer_id)
    for i, supplier in enumerate(data.suppliers):
        city = _settlement(supplier.city)
        entered = tenders_entered[supplier.id]
        seen = first_seen.get(supplier.id)
        age = (data.as_of - seen).days if seen and data.as_of else 0
        x[i] = [
            float(supplier.is_sole_trader),
            float(supplier.is_foreign),
            1.0 if _EMBS.match(supplier.id) else 0.0,
            1.0 if supplier.id.startswith("x-") else 0.0,
            1.0 if supplier.id.startswith("n-") else 0.0,
            vocab.city_log_frequency.get(city, 0.0),
            0.0 if city else 1.0,
            math.log1p(won[supplier.id]),
            math.log1p(value[supplier.id]),
            math.log1p(entered),
            math.log1p(len(buyers[supplier.id])),
            tenders_won[supplier.id] / entered if entered else 0.0,
            1.0 if entered else 0.0,
            math.log1p(lost_tenders[supplier.id]),
            math.log1p(max(age, 0)),
            0.0 if seen else 1.0,
            math.log1p(purchases[supplier.id]),
            math.log1p(len(purchase_buyers[supplier.id])),
            single[supplier.id] / known[supplier.id] if known[supplier.id] else 0.0,
            1.0 if known[supplier.id] else 0.0,
            math.log1p(partners[supplier.id]),
        ]
    return x


def _standardise(x: np.ndarray, keep: tuple[int, ...] = ()) -> torch.Tensor:
    """Numeric columns to mean 0 and standard deviation 1; 0/1 flags and `keep` stay."""
    x = np.asarray(x, dtype=np.float64)
    if x.shape[0] > 0:
        binary = np.all((x == 0) | (x == 1), axis=0)
        binary[list(keep)] = True
        mean = x.mean(axis=0)
        std = x.std(axis=0)
        scale = np.where(std > 0, std, 1.0)
        x = np.where(binary, x, (x - mean) / scale)
    return torch.tensor(x, dtype=torch.float32)


def _settlement(city: str | None) -> str:
    """The settlement a city field names, so "Скопје - Карпош", "Скопје Центар" and
    "Ченто-Скопје" all match "Скопје", and "с. Умин Дол - Куманово" its village."""
    name = _norm(city or "")
    if not name:
        return ""
    if "скопје" in name.split():
        return "скопје"
    first = next((part for part in re.split(r"[-/,]", (city or "").lower()) if part.strip()), "")
    words = _norm(first).split()
    while words and words[0] in ("с", "општина", "град"):
        words = words[1:]
    return " ".join(words) or name


_PLACEHOLDER_STREET = re.compile(r"(^| )(бб|bb)( |$)|без уличен систем")
_STREET_TYPE = re.compile(r"(^| )(ул|улица|бул|булевар)(?= |$)")


def _street(address: str | None) -> str:
    """The address without its street-type word, or "" when it's too short or a placeholder
    ("бб", "без уличен систем") that many unrelated firms share."""
    street = _norm(address or "")
    if len(street) < MIN_ADDRESS_LENGTH or _PLACEHOLDER_STREET.search(street):
        return ""
    return " ".join(_STREET_TYPE.sub(" ", street).split())


def _norm(value: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", value.lower()).split())
