"""Generated demo data, for the Scheme Families whose real data Argos lacks.

The organisers of the AJ HACK allow generated data where the real data isn't available or
would take too long to fetch. Restrictive Specification, Collusion, Price Anomaly and most
of Connected Supplier need tender documents, every offer, peer prices and ownership
records that Argos doesn't have yet. This module generates stand-ins for them, so every
Scheme Family can be shown and scored, and the GNN can read them.

What keeps it honest (docs/indicator-catalogue.md, "Generated signals"):

- **Stored apart.** Generated values go only into `generated_signal`, never into a table
  read from e-nabavki.
- **Labelled.** Each generated Risk Indicator has "(generated)" in its name, says "on
  generated demo data" in its sentence, and carries `"generated": true` in its evidence.
  The web app shows a badge on each such card and score.
- **Conditioned on the real data.** Each figure is drawn from a distribution that leans on
  the subject's real figures (its bid period, its number of offers, its Buyer's other
  Suppliers), so that about 5–10% of subjects are marked: a believable mix, not noise.
- **The same rules.** Nothing is generated about a Supplier that may not receive a Risk
  Score (ADR-0001), and a Possible Link is between name keys only, never names (ADR-0004).
- **Reproducible and removable.** Each subject's figures come from its own random stream,
  seeded by the run's seed, the signal and the subject's key, so they don't change when
  other subjects are added. `--clear` removes every generated row.

Run `uv run python -m pipeline.generated [--seed N | --clear]`: it replaces the generated
rows and recomputes every Risk Indicator and Risk Score in one new pipeline run.
"""

import argparse
import hashlib
import math
import random
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, delete, insert, text

from db.schema import generated_signal
from pipeline.evidence import source
from pipeline.parties import EMBS_PATTERN

GENERATOR_VERSION = 1
DEFAULT_SEED = 20261212

RESTRICTIVE_REQUIREMENTS = "generated_restrictive_requirements"
TIGHT_OFFER_SPREAD = "generated_tight_offer_spread"
BIDDERS_STAYED_AWAY = "generated_bidders_stayed_away"
PRICE_DEVIATION = "generated_price_deviation"
POSSIBLE_LINK = "generated_possible_link"

# The fields every generated Lot result's evidence has, before its indicator's own.
_LOT_FIELDS = ("generated", "seed", "generator_version", "notice_number", "lot_number")
_LOT_CONTEXT = ("lot_subject", "tender_id")

RESTRICTIVE_REQUIREMENTS_FIELDS = (
    *_LOT_FIELDS,
    *_LOT_CONTEXT,
    "requirement_score",
    "brand_name_requirements",
    "unusual_certificates",
    "bid_days",
    "offer_count",
)
TIGHT_OFFER_SPREAD_FIELDS = (
    *_LOT_FIELDS,
    *_LOT_CONTEXT,
    "offer_spread_percent",
    "offer_count",
    "offer_count_is_generated",
)
BIDDERS_STAYED_AWAY_FIELDS = (
    *_LOT_FIELDS,
    *_LOT_CONTEXT,
    "regular_bidders",
    "regular_bidders_absent",
    "cpv_division",
)
PRICE_DEVIATION_FIELDS = (
    *_LOT_FIELDS,
    *_LOT_CONTEXT,
    "deviation_percent",
    "price",
    "price_basis",
    "peer_median_price",
    "peer_count",
    "cpv_division",
)
POSSIBLE_LINK_FIELDS = (
    "generated",
    "seed",
    "generator_version",
    "contract_id",
    "contract_label",
    "notice_number",
    "buyer_id",
    "buyer_name",
    "supplier_id",
    "supplier_name",
    "name_key_match",
    "buyer_side_role",
    "supplier_side_role",
    "name_key",
    "pair_contracts",
)


# --- The indicators' queries: one result per subject with a generated signal ------------


def _lot_query(signal: str, state: str) -> str:
    """A Lot-level generated indicator's results: its signal for each Lot of a Tender Argos
    has, `state` deciding triggered or not. Each counts for its Tender."""
    return f"""
select g.subject_key,
    case when {state} then :triggered else :not_triggered end as state,
    g.value, null::text as no_data_reason, t.id as tender_id,
    null::text as buyer_id, null::text as supplier_id,
    g.evidence || jsonb_build_object(
        'generated', true, 'seed', g.seed, 'generator_version', g.generator_version,
        'notice_number', t.notice_number, 'lot_number', l.number, 'lot_subject', l.subject,
        'tender_id', t.id, 'source', {source("t.portal_url", "t.snapshot_id")}
    ) as evidence
from lot l
join tender t on t.id = l.tender_id
join generated_signal g on g.signal = '{signal}'
    and g.subject_key = t.notice_number || ':' || l.number
"""


RESTRICTIVE_REQUIREMENTS_QUERY = _lot_query(
    RESTRICTIVE_REQUIREMENTS, "g.value >= :min_requirement_score"
)
TIGHT_OFFER_SPREAD_QUERY = _lot_query(TIGHT_OFFER_SPREAD, "g.value <= :max_spread_percent")
BIDDERS_STAYED_AWAY_QUERY = _lot_query(BIDDERS_STAYED_AWAY, "g.value >= :min_absent_bidders")
PRICE_DEVIATION_QUERY = _lot_query(PRICE_DEVIATION, "g.value >= :min_deviation_percent")

# A Contract-level result for each Contract of a pair with a generated signal, counting for
# its Tender, its Buyer and its Supplier. Only pairs whose Supplier may receive a Risk Score
# have a signal; the join keeps to them again.
POSSIBLE_LINK_QUERY = f"""
select c.id::text as subject_key,
    case when g.value >= 1 then :triggered else :not_triggered end as state,
    g.value, null::text as no_data_reason, coalesce(c.tender_id, t.id) as tender_id,
    c.buyer_id, c.supplier_id,
    g.evidence || jsonb_build_object(
        'generated', true, 'seed', g.seed, 'generator_version', g.generator_version,
        'contract_id', c.id,
        'contract_label', coalesce(c.contract_number, '„' || c.subject || '“'),
        'notice_number', c.notice_number, 'buyer_id', b.id, 'buyer_name', b.name,
        'supplier_id', s.id, 'supplier_name', s.name,
        'source', {source("c.portal_url", "c.snapshot_id")}
    ) as evidence
from contract c
join generated_signal g on g.signal = '{POSSIBLE_LINK}'
    and g.subject_key = c.buyer_id || ':' || c.supplier_id
join buyer b on b.id = c.buyer_id
join supplier s on s.id = c.supplier_id
    and (s.id ~ '^{EMBS_PATTERN}$' or s.is_sole_trader)
left join tender t on t.notice_number = c.notice_number
"""


# --- The generator ---------------------------------------------------------------------


@dataclass(frozen=True)
class Signal:
    signal: str
    subject_key: str
    level: str
    family: str
    value: float
    evidence: Mapping[str, Any]


def _stream(seed: int, signal: str, subject_key: str) -> random.Random:
    """The subject's own random stream, the same on every run with the same seed."""
    digest = hashlib.sha256(f"{seed}:{signal}:{subject_key}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _poisson(rng: random.Random, mean: float) -> int:
    limit, count, product = math.exp(-mean), 0, rng.random()
    while product > limit:
        count += 1
        product *= rng.random()
    return count


_LOTS = """
select t.notice_number || ':' || l.number as subject_key,
    t.procedure_type, left(t.cpv_codes[1], 2) as cpv_division,
    extract(epoch from t.bid_deadline - t.published_at) / 86400 as bid_days,
    aw.offer_count, aw.lowest_offer, t.estimated_value / greatest(lots.total, 1) as estimate
from lot l
join tender t on t.id = l.tender_id
cross join lateral (select count(*) as total from lot where lot.tender_id = t.id) lots
left join lateral (
    select max(a.number_of_offers) filter (where a.number_of_offers >= 1) as offer_count,
        min(a.lowest_offer) filter (where a.lowest_offer > 0) as lowest_offer
    from award a
    join contract c on c.id = a.contract_id
    where c.notice_number = t.notice_number and a.lot_number = l.number
) aw on true
"""

_PAIRS = f"""
select c.buyer_id || ':' || c.supplier_id as subject_key, count(*) as pair_contracts,
    max(sb.buyers) as supplier_buyers, max(bs.suppliers) as buyer_suppliers
from contract c
join supplier s on s.id = c.supplier_id and (s.id ~ '^{EMBS_PATTERN}$' or s.is_sole_trader)
join (select supplier_id, count(distinct buyer_id) as buyers from contract group by 1) sb
    on sb.supplier_id = c.supplier_id
join (select buyer_id, count(distinct supplier_id) as suppliers from contract group by 1) bs
    on bs.buyer_id = c.buyer_id
group by c.buyer_id, c.supplier_id
"""


def _lot_signals(seed: int, lot: Any) -> Iterator[Signal]:
    key = lot.subject_key
    bid_days = round(float(lot.bid_days), 1) if lot.bid_days is not None else None
    offers = lot.offer_count
    short = bid_days is not None and bid_days < 8
    single = offers == 1

    # Restrictive Specification: how far the technical requirements narrow the field.
    rng = _stream(seed, RESTRICTIVE_REQUIREMENTS, key)
    score = 50 + 15 * rng.gauss(0, 1) + (10 if short else 0) + (8 if single else 0)
    score = min(max(round(score), 0), 100)
    yield Signal(
        RESTRICTIVE_REQUIREMENTS,
        key,
        "lot",
        "restrictive_specification",
        score,
        {
            "requirement_score": score,
            "brand_name_requirements": _poisson(rng, max(score - 40, 0) / 15),
            "unusual_certificates": _poisson(rng, max(score - 50, 0) / 20),
            "bid_days": bid_days,
            "offer_count": offers,
        },
    )

    # Collusion: offers close together where several were made; regular Bidders absent
    # where only one was.
    if single:
        rng = _stream(seed, BIDDERS_STAYED_AWAY, key)
        absent = _poisson(rng, 1.0)
        yield Signal(
            BIDDERS_STAYED_AWAY,
            key,
            "lot",
            "collusion",
            absent,
            {
                "regular_bidders": absent + _poisson(rng, 2.0),
                "regular_bidders_absent": absent,
                "cpv_division": lot.cpv_division,
            },
        )
    else:
        rng = _stream(seed, TIGHT_OFFER_SPREAD, key)
        count = offers if offers is not None else 2 + _poisson(rng, 1.5)
        spread = round(math.exp(rng.gauss(math.log(6), 1.1)) / math.sqrt(count / 2), 2)
        yield Signal(
            TIGHT_OFFER_SPREAD,
            key,
            "lot",
            "collusion",
            spread,
            {
                "offer_spread_percent": spread,
                "offer_count": count,
                "offer_count_is_generated": offers is None,
            },
        )

    # Price Anomaly: the Lot's price against a generated median of its peers.
    rng = _stream(seed, PRICE_DEVIATION, key)
    ratio = math.exp(rng.gauss(0.05 if single else 0.0, 0.28))
    deviation = round((ratio - 1) * 100, 2)
    price = lot.lowest_offer if lot.lowest_offer is not None else lot.estimate
    basis = "lowest_offer" if lot.lowest_offer is not None else "estimate"
    yield Signal(
        PRICE_DEVIATION,
        key,
        "lot",
        "price_anomaly",
        deviation,
        {
            "deviation_percent": deviation,
            "price": round(float(price), 2) if price is not None else None,
            "price_basis": basis if price is not None else None,
            "peer_median_price": round(float(price) / ratio, 2) if price is not None else None,
            "peer_count": 8 + _poisson(rng, 20),
            "cpv_division": lot.cpv_division,
        },
    )


def _pair_signal(seed: int, pair: Any) -> Signal:
    """Connected Supplier: whether a name key on the Buyer's side matches one on the
    Supplier's. More likely for a Supplier with few other Buyers and many Contracts here."""
    rng = _stream(seed, POSSIBLE_LINK, pair.subject_key)
    chance = 0.02 + (0.03 if pair.supplier_buyers == 1 else 0) + min(pair.pair_contracts, 5) * 0.006
    match = rng.random() < chance
    return Signal(
        POSSIBLE_LINK,
        pair.subject_key,
        "buyer_supplier_pair",
        "connected_supplier",
        1 if match else 0,
        {
            "name_key_match": match,
            "buyer_side_role": rng.choice(["contact_person", "signer"]) if match else None,
            "supplier_side_role": rng.choice(["owner", "manager"]) if match else None,
            "name_key": f"nk-{rng.getrandbits(32):08x}" if match else None,
            "pair_contracts": pair.pair_contracts,
        },
    )


def generate(connection: Connection, seed: int = DEFAULT_SEED) -> int:
    """Replace every generated signal with new ones from this seed. Returns their count."""
    connection.execute(delete(generated_signal))
    signals: list[Signal] = [
        signal for lot in connection.execute(text(_LOTS)) for signal in _lot_signals(seed, lot)
    ]
    signals += [_pair_signal(seed, pair) for pair in connection.execute(text(_PAIRS))]
    now = datetime.now(UTC)
    rows = [
        {
            "signal": s.signal,
            "subject_key": s.subject_key,
            "level": s.level,
            "family": s.family,
            "value": s.value,
            "evidence": dict(s.evidence),
            "seed": seed,
            "generator_version": GENERATOR_VERSION,
            "generated_at": now,
        }
        for s in signals
    ]
    for start in range(0, len(rows), 5000):
        connection.execute(insert(generated_signal), rows[start : start + 5000])
    return len(rows)


def clear(connection: Connection) -> None:
    connection.execute(delete(generated_signal))


def main(argv: list[str] | None = None) -> None:
    import pipeline
    from db import database_url, open_engine

    parser = argparse.ArgumentParser(prog="python -m pipeline.generated", description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--clear", action="store_true", help="remove every generated row")
    arguments = parser.parse_args(argv)
    with open_engine(database_url()) as engine:
        with engine.begin() as connection:
            if arguments.clear:
                clear(connection)
                print("Removed every generated signal.")
            else:
                count = generate(connection, arguments.seed)
                print(f"Generated {count} signals with seed {arguments.seed}.")
        run_id = pipeline.rescore(engine)
    print(f"Risk Indicators and Risk Scores recomputed in pipeline run {run_id}.")


if __name__ == "__main__":
    main()
