"""Offers: which prices a Contract record's figures make known.

A Contract record gives, for each Lot it covers, the number of offers and the highest and
lowest offer, and the Contract's value. It does not say which offer was the Supplier's:
of the 2-offer Lots of undivided Tenders in 529 live records of December 2026, the
Contract's value was the lowest offer in 28, the highest in 10, and neither in 10. So an
Offer's price is known only:
- on a Lot with one offer, or whose highest and lowest offer are equal;
- where exactly one choice of the highest or lowest offer per Lot adds up to the
  Contract's value without VAT;
- for the other Bidder of a 2-offer Lot, once the Supplier's price is known.

Zero means the portal doesn't know the figure.

A Lot's offers far below its share of the Contract's value are prices per unit
(electricity at 6.38 denars for a Contract of 7,000,000). Such a Lot is flagged and gives
no Offers, and its Contract's value is then no sum of offers. The share is the Contract's
value divided among the Lots it covers. Of the 104 Contracts of several Lots in those
records, 74 have a value between the sums of their Lots' lowest and highest offers, as
prices for whole Lots would give. Comparing each Lot with the whole value would flag 63
of their Lots; comparing it with its share flags none of them.
"""

import dataclasses
import itertools
from dataclasses import dataclass
from decimal import Decimal

from pipeline.reading import money

ONLY_OFFER = "only_offer"  # The Lot's one Offer
EQUAL_OFFERS = "equal_offers"  # The Lot's highest and lowest offer are equal
CONTRACT_VALUE = "contract_value"  # The Contract's value without VAT matches it
OTHER_OF_TWO = "other_of_two"  # A 2-Offer Lot's other Offer, once the Supplier's is known

# A Lot whose highest offer is less than this part of its share of the Contract's value
# has prices per unit.
_UNIT_PRICE_SHARE = Decimal("0.01")
# How far a sum of offers may be from the Contract's value, per Lot: the portal rounds
# some values to whole denars (an offer of 1,070,166,218.11 for a Contract of
# 1,070,166,218.00 without VAT).
_ROUNDING = Decimal("1.00")
# A Contract of more Lots than this, with two candidate offers each, is not matched:
# that would take more than 2**12 sums.
_MOST_LOTS_MATCHED = 12

Price = tuple[Decimal, str]  # An Offer's price, and how it is known


@dataclass(frozen=True)
class Lot:
    """A Lot a Contract covers, with its offers in figures."""

    number: int
    subject: str
    offers: int | None
    highest: Decimal | None
    lowest: Decimal | None
    unit_prices: bool = False  # Its offers are prices per unit (see `flag_unit_prices`)


def offer_price(value: object) -> Decimal | None:
    """An offer figure as the portal gives it; zero means the portal doesn't know it."""
    price = money(value)
    return price if price is not None and price > 0 else None


def flag_unit_prices(lots: list[Lot], value_without_vat: Decimal | None) -> list[Lot]:
    """The Lots, each flagged where its offers are prices per unit: its highest offer is
    less than 1% of its share of the Contract's value without VAT. A Lot whose highest
    offer is unknown is not flagged, and doesn't keep the others from being judged."""
    if value_without_vat is None or value_without_vat <= 0 or not lots:
        return lots
    least = value_without_vat / len(lots) * _UNIT_PRICE_SHARE
    return [
        dataclasses.replace(lot, unit_prices=lot.highest is not None and lot.highest < least)
        for lot in lots
    ]


def supplier_prices(lots: list[Lot], value_without_vat: Decimal | None) -> dict[int, Price]:
    """The Supplier's Offer on each Lot where its price is known, with how it is known.

    It is known on a Lot with one offer, and on a Lot whose highest and lowest offer are
    equal. On the other Lots it is the highest or the lowest offer only if the Contract's
    value without VAT says so: when exactly one choice of the highest or lowest offer per
    Lot adds up to that value, those are the Supplier's Offers. A Lot whose figures are
    unknown leaves the sum unknown, and so does a Lot of unit prices, which gives no
    Offers at all.
    """
    known: dict[int, Price] = {}
    undecided: list[tuple[int, Decimal, Decimal]] = []  # Number, highest and lowest offer
    all_known = True
    for lot in lots:
        if lot.unit_prices or not lot.offers or lot.highest is None or lot.lowest is None:
            all_known = False
        elif lot.highest == lot.lowest:
            known[lot.number] = (lot.highest, ONLY_OFFER if lot.offers == 1 else EQUAL_OFFERS)
        elif lot.offers > 1:
            undecided.append((lot.number, lot.highest, lot.lowest))
        else:  # One offer, yet two different prices: the figures contradict each other.
            all_known = False
    if undecided and all_known and value_without_vat is not None:
        rest = value_without_vat - sum((price for price, _ in known.values()), Decimal(0))
        known.update(_the_one_sum(undecided, rest, _ROUNDING * len(lots)))
    return known


def other_of_two(lot: Lot, price: Decimal) -> Decimal | None:
    """The other offer of a 2-offer Lot, given one of its two offers."""
    if lot.offers != 2 or lot.highest is None or lot.lowest is None:
        return None
    return lot.highest + lot.lowest - price


def _the_one_sum(
    lots: list[tuple[int, Decimal, Decimal]], total: Decimal, tolerance: Decimal
) -> dict[int, Price]:
    """The highest or lowest offer of each Lot, if exactly one such choice adds up to the
    total, give or take the tolerance; else nothing."""
    if len(lots) > _MOST_LOTS_MATCHED:
        return {}
    matching = [
        prices
        for prices in itertools.product(*((highest, lowest) for _, highest, lowest in lots))
        if abs(sum(prices, Decimal(0)) - total) <= tolerance
    ]
    if len(matching) != 1:
        return {}
    return {
        number: (price, CONTRACT_VALUE)
        for (number, _, _), price in zip(lots, matching[0], strict=True)
    }
