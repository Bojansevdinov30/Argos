"""The code catalogue of Risk Indicators: docs/indicator-catalogue.md, in code.

The written catalogue is the source of truth. Each entry here has the same ID, Scheme
Family, level, weight, parameters and defaults, no-data reasons and their texts, evidence
fields and templates as its written entry (tests/test_indicator_catalogue.py compares
them). To change one, change the written catalogue first and raise its version.

Each entry also has the query that computes its results (its formula and coverage rules)
and says which subjects its results count for, and how (the written catalogue's "Who gets
a Risk Score"). `pipeline.indicators` runs the queries, `pipeline.scorer` turns the results
into Risk Scores, and the API renders each result's sentence from here at read time
(`Indicator.sentence`), so no sentence is stored.

Wording follows ADR-0001: a Risk Indicator is a prompt for review, never a verdict.
Albanian may lag behind: where a text has no Albanian yet, the sentence's `sq` is null.
"""

import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal, get_args

from pipeline import generated, large_annex_increase, repeated_single_bidder, single_offer
from pipeline.parties import EMBS_PATTERN

CATALOGUE_VERSION = 2  # The written catalogue's version, and the weights version of Risk Scores

SchemeFamily = Literal[
    "restrictive_specification",
    "collusion",
    "connected_supplier",
    "price_anomaly",
    "procedural_abuse",
]
SCHEME_FAMILIES: tuple[SchemeFamily, ...] = get_args(SchemeFamily)
FAMILY_WEIGHTS: Mapping[SchemeFamily, int] = dict.fromkeys(SCHEME_FAMILIES, 1)  # In the composite
COMPOSITE: Literal["composite"] = "composite"

Language = Literal["mk", "en", "sq"]
LANGUAGES: tuple[Language, ...] = get_args(Language)

# A result's state. Indicator queries name them by these bind parameters: :triggered,
# :not_triggered and :no_data (`pipeline.indicators` binds them).
State = Literal["triggered", "not_triggered", "no_data"]
TRIGGERED: State = "triggered"
NOT_TRIGGERED: State = "not_triggered"
NO_DATA: State = "no_data"
STATES: tuple[State, ...] = get_args(State)

Level = Literal["lot", "contract", "buyer_supplier_pair"]
BUYER_SUPPLIER_PAIR: Level = "buyer_supplier_pair"
SubjectType = Literal["tender", "buyer", "supplier"]

# The fields every result's evidence card has, besides the indicator's own.
COMMON_EVIDENCE_FIELDS = (
    "indicator_id",
    "catalogue_version",
    "run_id",
    "level",
    "subject_key",
    "state",
    "coverage",
    "no_data_reason",
    "sentence",
    "source",
    "parameters",
)


def supplier_may_receive_a_risk_score(supplier: str) -> str:
    """The written catalogue's "Suppliers that may receive a Risk Score", as an SQL condition
    on the `supplier` row named `supplier`: one keyed by its 7-digit ЕМБС, or a Sole Trader
    whatever its key. Any other party could be a natural person (ADR-0001), so it gets no
    Buyer–Supplier pair result and no Risk Score."""
    return f"({supplier}.id ~ '^{EMBS_PATTERN}$' or {supplier}.is_sole_trader)"


def may_receive_a_risk_score(supplier_id: str, is_sole_trader: bool) -> bool:
    """The same rule in Python, for a Supplier's id and whether it is a Sole Trader."""
    return is_sole_trader or re.fullmatch(EMBS_PATTERN, supplier_id) is not None


@dataclass(frozen=True)
class Wording:
    """One text in each language. Albanian may lag: None until it is translated."""

    mk: str
    en: str
    sq: str | None = None

    def in_language(self, language: Language) -> str | None:
        text: str | None = getattr(self, language)
        return text


@dataclass(frozen=True)
class NoDataReason:
    code: str
    text: Wording


@dataclass(frozen=True)
class CountsFor:
    """A kind of subject an indicator's results count for, and its strength there.

    share: the triggered results over the results with data (Lots and Contracts, parts of
    one Tender). any: 1 when any result with data is triggered, else 0 (Buyer–Supplier
    pairs, for their Buyer and their Supplier). Results count for the subject named in
    their `tender_id`, `buyer_id` or `supplier_id`.

    The indicator applies at a subject (the written catalogue's "Applies there when") where
    it has at least one result there; or, for `always`, at every subject of the kind: every
    Tender, every Buyer, every Supplier that may receive a Risk Score. Where it applies
    without a result, its coverage there is 0.
    """

    subject_type: SubjectType
    strength: Literal["share", "any"]
    applies: Literal["with_results", "always"] = "with_results"


@dataclass(frozen=True)
class Indicator:
    id: str
    name: Wording
    family: SchemeFamily
    level: Level
    is_absolute: bool
    weight: int
    parameters: Mapping[str, Any]  # By name: the defaults the written catalogue gives
    no_data_reasons: tuple[NoDataReason, ...]  # In the order they are checked
    evidence_fields: tuple[str, ...]  # Besides the common ones
    template: Wording  # The sentence of a triggered result
    counts_for: tuple[CountsFor, ...]
    # The query giving its results, one row per subject, with the columns subject_key,
    # state, value, no_data_reason, tender_id, buyer_id, supplier_id and evidence. It binds
    # the parameters by their names, and the states as :triggered, :not_triggered and
    # :no_data.
    results_query: str
    # The evidence fields that order its results in a list, such as a Tender's.
    order_by: tuple[str, ...]
    # The evidence fields that hold a day (an ISO date), which a sentence shows as a day.
    days: tuple[str, ...] = ()
    # Reads generated demo data (`pipeline.generated`), not data from e-nabavki: the app
    # labels each of its results and the scores they count for.
    is_generated: bool = False

    def reason(self, code: str) -> NoDataReason:
        return next(reason for reason in self.no_data_reasons if reason.code == code)

    def sentence(
        self, state: State, no_data_reason: str | None, evidence: Mapping[str, Any]
    ) -> dict[Language, str | None]:
        """The result's plain sentence in each language; None where a text is missing."""
        return {
            language: self._sentence(language, state, no_data_reason, evidence)
            for language in LANGUAGES
        }

    def _sentence(
        self,
        language: Language,
        state: State,
        no_data_reason: str | None,
        evidence: Mapping[str, Any],
    ) -> str | None:
        name = self.name.in_language(language)
        if state == TRIGGERED:
            template = self.template.in_language(language)
            if template is None:
                return None
            values = {
                **self.parameters,
                **evidence,
                **{name: date.fromisoformat(evidence[name]) for name in self.days},
            }
            return template.format(
                **{key: _formatted(values[key], language) for key in placeholders(template)}
            )
        if state == NOT_TRIGGERED:
            shared = NOT_TRIGGERED_SENTENCE.in_language(language)
            return None if shared is None or name is None else shared.format(indicator_name=name)
        shared = NO_DATA_SENTENCE.in_language(language)
        reason = self.reason(no_data_reason).text.in_language(language) if no_data_reason else None
        if shared is None or name is None or reason is None:
            return None
        return shared.format(indicator_name=name, no_data_reason=reason)


def placeholders(template: str) -> set[str]:
    """The `{name}` placeholders of a template."""
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def _formatted(value: Any, language: Language) -> str:
    """A placeholder's value as the sentence shows it: days as calendar days, amounts and
    percentages to two decimals, texts as published."""
    if isinstance(value, bool):
        raise TypeError("A sentence has no place for a yes or no")
    if isinstance(value, date):
        if language == "en":
            return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"
        return f"{value.day:02}.{value.month:02}.{value.year}"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float | Decimal):
        english = f"{value:,.2f}"
        if language == "en":
            return english
        return english.replace(",", " ").replace(".", ",").replace(" ", ".")
    return str(value)


_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# The sentences of results that are not triggered (the written catalogue's "Shared sentences").
NOT_TRIGGERED_SENTENCE = Wording(
    mk="Индикатор за ризик „{indicator_name}“: не е означен според податоците што ги има Argos.",
    en="Risk Indicator “{indicator_name}”: not marked, on the data Argos has.",
)
NO_DATA_SENTENCE = Wording(
    mk="Индикатор за ризик „{indicator_name}“: Argos нема доволно податоци. {no_data_reason}",
    en="Risk Indicator “{indicator_name}”: Argos does not have enough data. {no_data_reason}",
)

SINGLE_OFFER = Indicator(
    id=single_offer.INDICATOR_ID,
    name=Wording(mk="Само една понуда", en="Single offer"),
    family="procedural_abuse",
    level="lot",
    is_absolute=True,
    weight=1,
    parameters={"excluded_procedure_types": ["ProcedureForTalkingWithoutPreviousAnnouncement"]},
    no_data_reasons=(
        NoDataReason(
            single_offer.NO_CONTRACT_RECORD,
            Wording(
                mk="Argos сѐ уште нема договор за овој дел, па не го знае бројот на понуди.",
                en="Argos has no Contract record for this Lot yet, so it doesn't know its "
                "number of offers.",
            ),
        ),
        NoDataReason(
            single_offer.OFFER_COUNT_MISSING,
            Wording(
                mk="Ниту еден договор за овој дел не го наведува бројот на понуди.",
                en="No Contract record of this Lot gives its number of offers.",
            ),
        ),
        NoDataReason(
            single_offer.OFFER_COUNT_CONTRADICTS_SUPPLIERS,
            Wording(
                mk="Договорите за овој дел наведуваат повеќе добавувачи отколку што е бројот "
                "на понуди.",
                en="The Contract records of this Lot name more Suppliers than the number of "
                "offers they give.",
            ),
        ),
    ),
    evidence_fields=single_offer.EVIDENCE_FIELDS,
    template=Wording(
        mk="Индикатор за ризик за преглед: за дел {lot_number} („{lot_subject}“) од тендерот "
        "со број на оглас {notice_number} е поднесена само една понуда. Тоа е повод за "
        "преглед, а не заклучок.",
        en="Risk Indicator for review: Lot {lot_number} (“{lot_subject}”) of the Tender with "
        "notice number {notice_number} received only one offer. This is a prompt for review, "
        "not a conclusion.",
    ),
    counts_for=(CountsFor("tender", "share"),),
    results_query=single_offer.RESULTS_QUERY,
    order_by=("notice_number", "lot_number"),
)

LARGE_ANNEX_INCREASE = Indicator(
    id=large_annex_increase.INDICATOR_ID,
    name=Wording(mk="Големо зголемување на вредноста со анекси", en="Large Annex value increase"),
    family="procedural_abuse",
    level="contract",
    is_absolute=True,
    weight=1,
    parameters={"min_increase_percent": 20.0},
    no_data_reasons=(
        NoDataReason(
            large_annex_increase.ANNEX_ORDER_UNKNOWN,
            Wording(
                mk="Анексите на овој договор немаат датум на објавување, па нивниот редослед "
                "не е познат.",
                en="Annexes to this Contract lack publication dates, so their order is unknown.",
            ),
        ),
        NoDataReason(
            large_annex_increase.CONTRACT_DATE_MISSING,
            Wording(
                mk="Записот на договорот не го наведува ниту датумот на склучување ниту "
                "датумот на објавување.",
                en="The Contract's record gives neither its signing date nor its publication date.",
            ),
        ),
        NoDataReason(
            large_annex_increase.ANNEX_VALUE_MISSING,
            Wording(
                mk="Анекс на овој договор не наведува употреблива вредност пред или по него.",
                en="An Annex to this Contract gives no usable value before or after it.",
            ),
        ),
        NoDataReason(
            large_annex_increase.ANNEXES_NOT_FETCHED,
            Wording(
                mk="Argos сѐ уште ги нема преземено сите анекси објавени откако е склучен "
                "договорот.",
                en="Argos has not yet fetched every Annex published since the Contract was signed.",
            ),
        ),
    ),
    evidence_fields=large_annex_increase.EVIDENCE_FIELDS,
    template=Wording(
        mk="Индикатор за ризик за преглед: по анексите, вредноста на договорот "
        "{contract_label} од тендерот со број на оглас {notice_number} е за "
        "{increase_percent}% повисока, од {value_before} на {value_now} денари со ДДВ. Argos "
        "го означува секое зголемување од {min_increase_percent}% или повеќе. Тоа е повод за "
        "преглед, а не заклучок.",
        en="Risk Indicator for review: after its Annexes, the value of Contract "
        "{contract_label} of the Tender with notice number {notice_number} is "
        "{increase_percent}% higher, from {value_before} to {value_now} denars with VAT. "
        "Argos marks an increase of {min_increase_percent}% or more. This is a prompt for "
        "review, not a conclusion.",
    ),
    counts_for=(CountsFor("tender", "share", applies="always"),),
    results_query=large_annex_increase.RESULTS_QUERY,
    order_by=("notice_number", "contract_id"),
)

REPEATED_SINGLE_BIDDER = Indicator(
    id=repeated_single_bidder.INDICATOR_ID,
    name=Wording(
        mk="Ист единствен понудувач кај ист договорен орган",
        en="Repeated single Bidder at one Buyer",
    ),
    family="connected_supplier",
    level="buyer_supplier_pair",
    is_absolute=True,
    weight=1,
    parameters={"min_tenders": 3, "window_months": 24},
    no_data_reasons=(
        NoDataReason(
            repeated_single_bidder.OFFER_COUNTS_UNKNOWN,
            Wording(
                mk="За некои од тендерите на овој пар бројот на понуди не е познат, а со нив "
                "парот би можел да го достигне прагот.",
                en="Some of this pair's Tenders lack a usable number of offers, and with them "
                "the pair could reach the threshold.",
            ),
        ),
        NoDataReason(
            repeated_single_bidder.CONTRACTS_NOT_FETCHED,
            Wording(
                mk="Argos сѐ уште ги нема преземено сите договори објавени во овој период.",
                en="Argos has not yet fetched every Contract published in the window.",
            ),
        ),
    ),
    evidence_fields=repeated_single_bidder.EVIDENCE_FIELDS,
    template=Wording(
        mk="Индикатор за ризик за преглед: од {window_start} до {window_end}, добавувачот "
        "{supplier_name} склучи договори со договорниот орган {buyer_name} во "
        "{single_offer_tenders} различни тендери, во секој од нив како единствен понудувач за "
        "барем еден дел. Argos го означува ова од {min_tenders} тендери нагоре. Тоа е повод за "
        "преглед на овој пар договорен орган–добавувач, а не заклучок.",
        en="Risk Indicator for review: from {window_start} to {window_end}, Supplier "
        "{supplier_name} signed Contracts with Buyer {buyer_name} in {single_offer_tenders} "
        "different Tenders, in each as the only Bidder for at least one Lot. Argos marks this "
        "from {min_tenders} Tenders up. This is a prompt to review this Buyer–Supplier pair, "
        "not a conclusion.",
    ),
    # Buyer: always. Supplier: when it may receive a Risk Score, which the scorer's
    # "always" already keeps to (`supplier_may_receive_a_risk_score`).
    counts_for=(
        CountsFor("buyer", "any", applies="always"),
        CountsFor("supplier", "any", applies="always"),
    ),
    results_query=repeated_single_bidder.RESULTS_QUERY,
    order_by=("buyer_name", "supplier_name"),
    days=repeated_single_bidder.DAYS,
)

# The generated signals (the written catalogue's "Generated signals"): stand-ins for the data
# Argos lacks, each labelled as generated in its name, its sentence and its evidence.
_ON_GENERATED_DATA = Wording(mk="врз генерирани демо податоци", en="on generated demo data")

GENERATED_RESTRICTIVE_REQUIREMENTS = Indicator(
    id=generated.RESTRICTIVE_REQUIREMENTS,
    name=Wording(
        mk="Тесни технички барања (генерирано)", en="Narrow technical requirements (generated)"
    ),
    family="restrictive_specification",
    level="lot",
    is_absolute=True,
    weight=1,
    parameters={"min_requirement_score": 75},
    no_data_reasons=(),
    evidence_fields=generated.RESTRICTIVE_REQUIREMENTS_FIELDS,
    template=Wording(
        mk=f"Индикатор за ризик за преглед, {_ON_GENERATED_DATA.mk}: техничките барања за дел "
        "{lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number} имаат "
        "оценка {requirement_score} од 100 за тоа колку го стеснуваат кругот на понудувачи. "
        "Argos ја означува оценката од {min_requirement_score} нагоре. Тоа е повод за "
        "преглед, а не заклучок.",
        en=f"Risk Indicator for review, {_ON_GENERATED_DATA.en}: the technical requirements of "
        "Lot {lot_number} (“{lot_subject}”) of the Tender with notice number {notice_number} "
        "score {requirement_score} of 100 for how far they narrow the field of Bidders. Argos "
        "marks a score from {min_requirement_score} up. This is a prompt for review, not a "
        "conclusion.",
    ),
    counts_for=(CountsFor("tender", "share"),),
    results_query=generated.RESTRICTIVE_REQUIREMENTS_QUERY,
    order_by=("notice_number", "lot_number"),
    is_generated=True,
)

GENERATED_TIGHT_OFFER_SPREAD = Indicator(
    id=generated.TIGHT_OFFER_SPREAD,
    name=Wording(mk="Мала разлика меѓу понудите (генерирано)", en="Tight offer spread (generated)"),
    family="collusion",
    level="lot",
    is_absolute=True,
    weight=1,
    parameters={"max_spread_percent": 1.0},
    no_data_reasons=(),
    evidence_fields=generated.TIGHT_OFFER_SPREAD_FIELDS,
    template=Wording(
        mk=f"Индикатор за ризик за преглед, {_ON_GENERATED_DATA.mk}: за дел {{lot_number}} "
        "(„{lot_subject}“) од тендерот со број на оглас {notice_number}, двете најниски од "
        "{offer_count} понуди се разликуваат само за {offer_spread_percent}%. Argos ја "
        "означува разликата до {max_spread_percent}%. Тоа е повод за преглед, а не заклучок.",
        en=f"Risk Indicator for review, {_ON_GENERATED_DATA.en}: for Lot {{lot_number}} "
        "(“{lot_subject}”) of the Tender with notice number {notice_number}, the two lowest "
        "of {offer_count} offers differ by only {offer_spread_percent}%. Argos marks a "
        "difference of up to {max_spread_percent}%. This is a prompt for review, not a "
        "conclusion.",
    ),
    counts_for=(CountsFor("tender", "share"),),
    results_query=generated.TIGHT_OFFER_SPREAD_QUERY,
    order_by=("notice_number", "lot_number"),
    is_generated=True,
)

GENERATED_BIDDERS_STAYED_AWAY = Indicator(
    id=generated.BIDDERS_STAYED_AWAY,
    name=Wording(
        mk="Редовните понудувачи изостанаа (генерирано)",
        en="Regular Bidders stayed away (generated)",
    ),
    family="collusion",
    level="lot",
    is_absolute=True,
    weight=1,
    parameters={"min_absent_bidders": 3},
    no_data_reasons=(),
    evidence_fields=generated.BIDDERS_STAYED_AWAY_FIELDS,
    template=Wording(
        mk=f"Индикатор за ризик за преглед, {_ON_GENERATED_DATA.mk}: за дел {{lot_number}} "
        "(„{lot_subject}“) од тендерот со број на оглас {notice_number} е поднесена само една "
        "понуда, а {regular_bidders_absent} од {regular_bidders} понудувачи што редовно "
        "нудат на овој пазар не понудија. Argos го означува ова од {min_absent_bidders} "
        "понудувачи нагоре. Тоа е повод за преглед, а не заклучок.",
        en=f"Risk Indicator for review, {_ON_GENERATED_DATA.en}: Lot {{lot_number}} "
        "(“{lot_subject}”) of the Tender with notice number {notice_number} received one "
        "offer, and {regular_bidders_absent} of {regular_bidders} Bidders that regularly bid "
        "in this market did not bid. Argos marks this from {min_absent_bidders} Bidders up. "
        "This is a prompt for review, not a conclusion.",
    ),
    counts_for=(CountsFor("tender", "share"),),
    results_query=generated.BIDDERS_STAYED_AWAY_QUERY,
    order_by=("notice_number", "lot_number"),
    is_generated=True,
)

GENERATED_PRICE_DEVIATION = Indicator(
    id=generated.PRICE_DEVIATION,
    name=Wording(
        mk="Цена многу над споредливите (генерирано)", en="Price far above peers (generated)"
    ),
    family="price_anomaly",
    level="lot",
    is_absolute=False,
    weight=1,
    parameters={"min_deviation_percent": 50.0},
    no_data_reasons=(),
    evidence_fields=generated.PRICE_DEVIATION_FIELDS,
    template=Wording(
        mk=f"Индикатор за ризик за преглед, {_ON_GENERATED_DATA.mk}: цената на дел "
        "{lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number} е за "
        "{deviation_percent}% над медијаната на {peer_count} споредливи набавки. Argos ја "
        "означува разликата од {min_deviation_percent}% нагоре. Тоа е повод за преглед, а не "
        "заклучок.",
        en=f"Risk Indicator for review, {_ON_GENERATED_DATA.en}: the price of Lot {{lot_number}} "
        "(“{lot_subject}”) of the Tender with notice number {notice_number} is "
        "{deviation_percent}% above the median of {peer_count} comparable purchases. Argos "
        "marks a difference from {min_deviation_percent}% up. This is a prompt for review, "
        "not a conclusion.",
    ),
    counts_for=(CountsFor("tender", "share"),),
    results_query=generated.PRICE_DEVIATION_QUERY,
    order_by=("notice_number", "lot_number"),
    is_generated=True,
)

GENERATED_POSSIBLE_LINK = Indicator(
    id=generated.POSSIBLE_LINK,
    name=Wording(
        mk="Можна врска меѓу договорниот орган и добавувачот (генерирано)",
        en="Possible Link between Buyer and Supplier (generated)",
    ),
    family="connected_supplier",
    level="contract",
    is_absolute=True,
    weight=1,
    parameters={},
    no_data_reasons=(),
    evidence_fields=generated.POSSIBLE_LINK_FIELDS,
    template=Wording(
        mk=f"Индикатор за ризик за преглед, {_ON_GENERATED_DATA.mk}: клуч на име од страната "
        "на договорниот орган {buyer_name} се совпаѓа со клуч на име од страната на "
        "добавувачот {supplier_name}, кој го склучи договорот {contract_label} од тендерот со "
        "број на оглас {notice_number}. Тоа е само можна врска и повод за преглед на овој пар "
        "договорен орган–добавувач, а не заклучок.",
        en=f"Risk Indicator for review, {_ON_GENERATED_DATA.en}: a name key on the side of "
        "Buyer {buyer_name} matches a name key on the side of Supplier {supplier_name}, which "
        "signed Contract {contract_label} of the Tender with notice number {notice_number}. "
        "This is only a Possible Link, and a prompt to review this Buyer–Supplier pair, not a "
        "conclusion.",
    ),
    counts_for=(
        CountsFor("tender", "share"),
        CountsFor("buyer", "any"),
        CountsFor("supplier", "any"),
    ),
    results_query=generated.POSSIBLE_LINK_QUERY,
    order_by=("notice_number", "contract_id"),
    is_generated=True,
)

GENERATED: tuple[Indicator, ...] = (
    GENERATED_RESTRICTIVE_REQUIREMENTS,
    GENERATED_TIGHT_OFFER_SPREAD,
    GENERATED_BIDDERS_STAYED_AWAY,
    GENERATED_PRICE_DEVIATION,
    GENERATED_POSSIBLE_LINK,
)

# In the order the engine computes them: repeated_single_bidder reads single_offer's results.
CATALOGUE: tuple[Indicator, ...] = (
    SINGLE_OFFER,
    LARGE_ANNEX_INCREASE,
    REPEATED_SINGLE_BIDDER,
    *GENERATED,
)
BY_ID: Mapping[str, Indicator] = {indicator.id: indicator for indicator in CATALOGUE}
