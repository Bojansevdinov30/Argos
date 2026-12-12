# Risk Indicator catalogue

Catalogue version: **2** (2026-12-12). It covers the first three Risk Indicators, and five generated signals that stand in for the data Argos lacks (see [Generated signals](#generated-signals)). Issue #51 stays open until this document covers the whole catalogue (see [Later](#later)).

This document fixes, for every Risk Indicator Argos computes, its exact formula, parameters, weight, coverage rule, evidence and wording. The code catalogue (from #14 on) is built from this document and must match it: the same IDs, Scheme Families, levels, weights, parameter names and defaults, and template placeholders. To change any of them, change this document first and raise the catalogue version, then change the code. The methodology page is generated from the code.

Every default is a starting point, chosen on the data fetched so far. The backfill goes newest first, back to 2019. On 2026-12-12 the deployed database had fetched every Contract and Annex completely for only about six weeks (2026-11-01 to 2026-12-11), plus some earlier records. The figures quoted below are from that whole database on that day. Tune the defaults on more data, in this document first.

Two decisions bind every entry:

- **ADR-0001.** A Risk Indicator is a prompt for review, never a verdict. The wording says "Risk Indicator" or "индикатор за ризик", and "for review" or "за преглед". It never uses the words `tests/support/wording.py` guards against, and never calls a Buyer, Supplier or Tender suspicious or unlawful. No natural person other than a Sole Trader gets a Risk Score.
- **ADR-0003.** No indicator reads appeal data. None of the three reads the `cancellation` table either, so the appeal outcome stored there (`cancellation.reason_code` 10) is never read.

## Conventions

### How an entry is laid out

Each indicator has a `### <id>` heading, followed in this order by:

1. a field table, `Field | Value`, with the same fields in the same order for every indicator;
2. `#### Formula`: numbered steps;
3. `#### Parameters`: a table `Parameter | Default | Reason`. Defaults are JSON literals;
4. `#### No data`: a table `Reason | en | mk` of the codes that make a result "no data", in the order they are checked;
5. `#### Evidence`: a table `Field | Meaning` of the fields the indicator adds to the [common evidence](#evidence-common-to-every-result);
6. `#### Wording`: the Macedonian and English templates for a triggered result, each in a fenced block, then the placeholders.

A test in #14 can read these tables and compare them with the code catalogue.

### Results

Each result has one of three states:

- `triggered`: the data shows the pattern.
- `not_triggered`: the data Argos has is enough to say the pattern isn't there.
- `no_data`: Argos can't tell. A result with no data never counts as 0 or as "not triggered".

When an indicator does not apply to a subject (each entry says when), Argos writes no result for it. That is different from "no data", and it doesn't lower coverage.

Each result also has:

- a `value`: the indicator's own figure, or null when it can't be computed;
- a binary coverage flag (`data` or `no_data`).

The level IDs are `lot`, `contract` and `buyer_supplier_pair`. The Risk Scores' subjects are `tender`, `buyer` and `supplier`.

### Subject keys

| Level | Key | Example | How to split it |
|---|---|---|---|
| `lot` | `{notice_number}:{lot_number}`: `contract.notice_number` and `award.lot_number`, or `tender.notice_number` and `lot.number` | `16185/2026:3` | at the last `:` |
| `contract` | `contract.id`, lower-case | `488c8fee-62e8-4337-b02b-dda5fa528bb2` | n/a |
| `buyer_supplier_pair` | `{buyer_id}:{supplier_id}`, from `contract.buyer_id` and `contract.supplier_id` | `b-0123456789abcdef:5774969` | at the first `:`. A Buyer ID is `b-` and 16 hex digits. |

A Lot is keyed by its Tender's notice number, not by `lot.tender_id`, because most Contracts don't link to a Tender yet. On 2026-12-12 only 347 of 3,662 Contracts on the deployed database did.

### Days

A day is a calendar day in Skopje (`Europe/Skopje`). The day of a timestamp such as `contract.published_at` is its date in Skopje time.

### Fetched completely

Some coverage rules need to know whether Argos has seen every record of a kind for a run of days. They use the `backfill_window` table, which holds one row per window of one record kind fetched completely, list pages and detail records together.

- **Final days.** A `backfill_window` row of a kind makes each of its days final, from `first_day` to whichever comes first:
  - `last_day`;
  - the UTC date of `completed_at`, minus 2 days.

  This is the rule of `_is_final` in `scraper/backfill.py`, applied day by day. Records keep being published under recent dates, so a day is final only once a window holding it was complete a whole day after that day ended. A day that is not final may still gain records.
- **Fetched through.** A kind is fetched through `D(kind)`, its latest final day.
- **Fetched completely.** A kind is fetched completely from day `a` to day `b` when `a <= b` and every day from `a` to `b` is final.

The kinds used here are `contracts` and `annexes`, the names in `scraper/kinds.py`. Today only the backfill writes `backfill_window`. The daily refresh (#6) must record the windows it completes in the same way, or these coverage rules will stop at the backfill's last final day.

### Suppliers that may receive a Risk Score

`pipeline/parties.py` keys a Supplier in one of three ways:

- by its 7-digit ЕМБС. Argos assumes, and this is to verify, that an ЕМБС identifies an entity registered in the Central Registry: a company or a Sole Trader.
- by `x-` and a registration number that is not an ЕМБС. These are mostly foreign Bidders, such as `x-FN61689W`.
- by `n-` and a digest of its name, when the record gives no usable number. This includes every party whose number could be a person's ЕМБГ, which is never stored.

A Supplier **may receive a Risk Score** when `supplier.id` is a 7-digit ЕМБС or `supplier.is_sole_trader` is true. A Sole Trader may receive one whatever its key: Sole Traders are found by name, and one keyed `n-` stays a Sole Trader.

For an `x-` or `n-` Supplier that is not a Sole Trader, Argos can't tell that it isn't a natural person. So:

- it gets no Supplier Risk Score;
- no `buyer_supplier_pair` result is written for it. A pair result is a Risk Indicator about the Supplier and counts for its Risk Score. As a result, its Buyer loses that pair's signal. This is a known gap.
- its Lots and Contracts still count for their Tender, because those results are about the Tender. Their evidence may list its `supplier_id`, as the Tender page does.

### Evidence common to every result

The evidence-card payload of every result has these fields, plus the indicator's own:

| Field | Meaning |
|---|---|
| `indicator_id` | The indicator's ID. |
| `catalogue_version` | This document's version, `2`. It is also the weights version stored with each Risk Score. |
| `run_id` | The `pipeline_run.id` that computed the result. |
| `level`, `subject_key` | The level ID and the [subject key](#subject-keys). |
| `state` | `triggered`, `not_triggered` or `no_data`. |
| `coverage` | The coverage flag: `data`, or `no_data` when the state is `no_data`. |
| `no_data_reason` | A code from the indicator's No data table, or null. |
| `sentence` | The plain sentence, keyed by language: `{mk, en, sq}`. It is the indicator's template when triggered, else the matching [shared sentence](#shared-sentences). See [Sentences and placeholders](#sentences-and-placeholders). |
| `source` | Where the main figure was read: a `source` object (below). Each entry says which page. |
| `parameters` | The parameter values used, by name. |

A **`source` object** is `{portal_url, snapshot_id, fetched_at, content_hash}`:

- `portal_url` is the e-nabavki page;
- `snapshot_id` is the snapshot it was read from;
- `fetched_at` is that snapshot's `snapshot.fetched_at`;
- `content_hash` is its `snapshot.content_hash`, the SHA-256 of the response body (ADR-0002).

Every row listed inside the evidence, such as a Lot's Contract records, has its own `source`.

### Sentences and placeholders

The server renders every sentence from the code catalogue, which holds each template in Macedonian, English and Albanian. The API returns the result in `sentence`. The web catalogues hold only the evidence card's labels, never the templates.

This document gives the mk and en templates. The sq ones are translated in the code catalogue and may lag. While one is missing, `sentence.sq` is null and the UI shows `sentence.mk`.

Placeholders are written `{name}`. The server formats each value for the language of the sentence:

- days as calendar days;
- amounts in denars to two decimals;
- percentages to two decimals;
- texts as published.

### Shared sentences

These are for results that are not triggered. `{indicator_name}` is the entry's name in that language. `{no_data_reason}` is the reason's text from the entry's No data table, in that language.

Not triggered:

```text
mk: Индикатор за ризик „{indicator_name}“: не е означен според податоците што ги има Argos.
en: Risk Indicator “{indicator_name}”: not marked, on the data Argos has.
```

No data:

```text
mk: Индикатор за ризик „{indicator_name}“: Argos нема доволно податоци. {no_data_reason}
en: Risk Indicator “{indicator_name}”: Argos does not have enough data. {no_data_reason}
```

## Indicators

### single_offer

| Field | Value |
|---|---|
| ID | `single_offer` |
| Name (en) | Single offer |
| Name (mk) | Само една понуда |
| Scheme Family | Procedural Abuse (`procedural_abuse`) |
| Level | Lot (`lot`) |
| Absolute or peer-relative | Absolute |
| Weight in family | `1` |
| Subject and key | A Lot that a Contract record covers, or a Lot of a Tender Argos has, keyed `{notice_number}:{lot_number}`. |
| Value | `offer_count`: the Lot's number of offers. |
| Triggered when | `offer_count` is exactly 1. |
| Applies to | Every such Lot, except Lots of Tenders run under the Procedure Types in `excluded_procedure_types` (Formula step 2). |
| Data needed | `award.contract_id`, `award.lot_number`, `award.subject`, `award.number_of_offers`, `award.offers_are_unit_prices`; `contract.notice_number`, `contract.supplier_id`, `contract.procedure_type`, `contract.is_framework_agreement`, `contract.tender_id`, `contract.published_at`, `contract.portal_url`, `contract.snapshot_id`; `tender.id`, `tender.notice_number`, `tender.procedure_type`, `tender.portal_url`, `tender.snapshot_id`; `lot.tender_id`, `lot.number`, `lot.subject`; `snapshot.fetched_at`, `snapshot.content_hash`. |
| Rolls up to | Its Tender, as the share of its Lots with data that are triggered. Not to its Buyer or Supplier. |

#### Formula

1. **The Lots.** Take the union, by key, of two sets of Lots:
   - every `award` row with its `contract` row (`award.contract_id = contract.id`), keyed by (`contract.notice_number`, `award.lot_number`);
   - every `lot` row with its `tender` row, keyed by (`tender.notice_number`, `lot.number`). This set leaves out a Tender whose notice number another `tender` row also has: the key would be ambiguous, and `dq_notice_number_shared` lists it.

   A Lot's **rows** are its `award` rows with their `contract` rows. A Lot of a Tender with no Contract record yet has none.
2. **Procedure Type.** The indicator doesn't apply, and no result is written, when:
   - the Lot has rows and any of them has `contract.procedure_type` in `excluded_procedure_types`; or
   - the Lot has no rows and its `tender.procedure_type` is in that list.

   A null Procedure Type doesn't exclude a Lot. Both columns hold the portal's codes for the Procedure Types `pipeline/contracts.py` knows, `TypeOfProcedureId` 7 among them.
3. If the Lot has no rows, the result is `no_data` (`no_contract_record`). A Lot that was cancelled stays so, because Argos doesn't read cancellations (see ADR-0003 above). That lowers coverage, not the score.
4. Collect the Lot's valid counts: the values of `award.number_of_offers` that are not null and at least 1. A Lot was awarded, so 0 means the count is unknown, not that nobody bid. If there are no valid counts, the result is `no_data` (`offer_count_missing`).
5. Set `offer_count` to the largest valid count. Taking the largest means a Lot is triggered only when no record of it says it had more than one offer.
6. Count the distinct `contract.supplier_id` among the Lot's rows. If there are 2 or more but `offer_count` is 1, the figures contradict each other: each Supplier made an Offer. The result is `no_data` (`offer_count_contradicts_suppliers`).
7. Otherwise the result is `triggered` when `offer_count` = 1 and `not_triggered` when `offer_count` >= 2.

Which rows count:

- **Framework agreements** are included. A framework agreement with one offer had one Bidder. When a framework agreement has several Suppliers, its Lot appears in one Contract record per Supplier, and step 6 keeps the figures honest.
- **Lots whose offers are unit prices** (`offers_are_unit_prices`) are included. That flag says the offer amounts are prices per unit. The number of offers is still a count.
- **A joint Offer** counts as one offer, as the portal counts it.
- **Call-offs** (`call_off`) and **Direct Purchases** (`direct_purchase`) have no offers and are not read.

**One Lot in several Contract records.** A Lot can appear in several Contract records: a framework agreement signed with several Suppliers, or a Contract record published again. Then:

- The Lot still gives one result, attributed to the Lot only and never to a Supplier.
- It counts for no Supplier's Risk Score.
- A triggered Lot always has exactly one Supplier, because step 6 makes a Lot with several Suppliers either not triggered or "no data". So when `repeated_single_bidder` counts the Lot for a Buyer–Supplier pair, there is one pair to count it for.

**Its Tender.** The Lot rolls up to `lot.tender_id`, or to `contract.tender_id` of its rows. Both name the one Tender with the Lot's notice number, once Argos has it.

**Main row.** The main row is the Lot's row whose Contract has the earliest `published_at` (nulls last), then the smallest `contract.id`. `source` is that Contract's page (`contract.portal_url`), which shows the number of offers, with the snapshot of `contract.snapshot_id`. A Lot without rows takes its `source` from its Tender's page (`tender.portal_url`) and `tender.snapshot_id`.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `excluded_procedure_types` | `["ProcedureForTalkingWithoutPreviousAnnouncement"]` | This is the Procedure Type of negotiation without a published notice, the portal's code for `TypeOfProcedureId` 7. In a Tender run under it, the Buyer chooses whom to negotiate with instead of inviting the market, so the number of offers says little about competition. That the law lets such a Tender run with one invited Bidder is a guess to verify. The future non-open Procedure Type indicator (#17) is the one that speaks about these Tenders. |

There is no threshold parameter. The spec makes any single offer an absolute indicator (#1, "Peer Groups"). On 2026-12-12, 4,269 of 8,334 Awards on the deployed database (51%) had one offer. So this indicator alone separates Tenders poorly. The peer-relative ranking comes with Peer Groups (#15).

#### No data

| Reason | en | mk |
|---|---|---|
| `no_contract_record` | Argos has no Contract record for this Lot yet, so it doesn't know its number of offers. | Argos сѐ уште нема договор за овој дел, па не го знае бројот на понуди. |
| `offer_count_missing` | No Contract record of this Lot gives its number of offers. | Ниту еден договор за овој дел не го наведува бројот на понуди. |
| `offer_count_contradicts_suppliers` | The Contract records of this Lot name more Suppliers than the number of offers they give. | Договорите за овој дел наведуваат повеќе добавувачи отколку што е бројот на понуди. |

#### Evidence

| Field | Meaning |
|---|---|
| `notice_number` | The notice number of the Lot's Tender. |
| `lot_number` | The Lot's number. |
| `lot_subject` | `award.subject` of the main row, or else `lot.subject`. |
| `offer_count` | The value: the largest valid count, or null. |
| `tender_id` | The Lot's Tender, or null while Argos has no Tender with this notice number. |
| `procedure_type` | `contract.procedure_type` of the main row, or else `tender.procedure_type`. |
| `offers_are_unit_prices` | True when any of the Lot's rows has `offers_are_unit_prices`. |
| `contracts` | One item per Lot row: `contract_id`, `supplier_id`, `is_framework_agreement`, `number_of_offers`, `published_at`, `source`. Empty for a Lot without rows. |

#### Wording

```text
Индикатор за ризик за преглед: за дел {lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number} е поднесена само една понуда. Тоа е повод за преглед, а не заклучок.
```

```text
Risk Indicator for review: Lot {lot_number} (“{lot_subject}”) of the Tender with notice number {notice_number} received only one offer. This is a prompt for review, not a conclusion.
```

Placeholders: `{lot_number}`, `{lot_subject}`, `{notice_number}`, from the evidence fields of the same names. The template doesn't name the Supplier, because the result is about the Lot. An undivided Tender has exactly one Lot, Lot 1.

### large_annex_increase

| Field | Value |
|---|---|
| ID | `large_annex_increase` |
| Name (en) | Large Annex value increase |
| Name (mk) | Големо зголемување на вредноста со анекси |
| Scheme Family | Procedural Abuse (`procedural_abuse`) |
| Level | Contract (`contract`) |
| Absolute or peer-relative | Absolute. The peer-relative "Annex inflation" of #17 comes with Peer Groups (#15), under its own ID `annex_inflation`. |
| Weight in family | `1` |
| Subject and key | A Contract Argos has (`contract` row), keyed by `contract.id`. |
| Value | `increase_percent`: how far the Contract's value with VAT rose through its Annexes, in percent of its value before the first of them. |
| Triggered when | `increase_percent` >= `min_increase_percent`. |
| Applies to | Every `contract` row, framework agreements included (an Annex can raise a ceiling). |
| Data needed | `annex.id`, `annex.contract_id`, `annex.published_at`, `annex.old_value_with_vat`, `annex.new_value_with_vat`, `annex.value_increase_percent`, `annex.legal_grounds`, `annex.portal_url`, `annex.snapshot_id`; `contract.id`, `contract.notice_number`, `contract.contract_number`, `contract.subject`, `contract.signed_on`, `contract.published_at`, `contract.value_with_vat`, `contract.is_framework_agreement`, `contract.tender_id`, `contract.portal_url`, `contract.snapshot_id`; `backfill_window` rows of kind `annexes`; `snapshot.fetched_at`, `snapshot.content_hash`. |
| Rolls up to | Its Tender (`contract.tender_id`) when it links to one, as the share of the Tender's Contracts with data that are triggered. Not to its Buyer or Supplier. |

#### Formula

`annex.value_increase_percent` is measured per Annex, against the value just before that Annex. An earlier Annex may have set that value (`pipeline/annexes.py`). So one Annex's figure is not the Contract's increase: chained Annexes have to be combined. This indicator measures from the value before the first Annex to the value after the last.

1. Take the Contract's linked Annexes: the `annex` rows with `annex.contract_id = contract.id`. An Annex whose Contract Argos doesn't have yet has a null `contract_id` and counts for no Contract until a later run links it. On 2026-12-12 only 4 of 69 Annexes on the deployed database were linked.
2. An Annex is **usable** when `old_value_with_vat` > 0 and `new_value_with_vat` is not null. It is **unusable** otherwise.
3. Order the usable Annexes by `published_at`, then by `annex.id`. If there are two or more usable Annexes and any of them has a null `published_at`, the order is unknown. The result is `no_data` (`annex_order_unknown`).
4. If there is at least one usable Annex:
   - `value_before` = the `old_value_with_vat` of the first;
   - `value_now` = the `new_value_with_vat` of the last;
   - `increase_percent` = (`value_now` − `value_before`) ÷ `value_before` × 100, rounded to two decimals as `pipeline/annexes.py` rounds `value_increase_percent`.

   A cut between two raises counts against them. If there is no usable Annex, `increase_percent` is 0.00 and `value_before` and `value_now` are null.
5. **Triggered** when `increase_percent` >= `min_increase_percent`. The known Annexes already show the increase, so coverage doesn't matter here. The rounded figure is compared, so the sentence and the trigger agree.
6. Otherwise, find the first day an Annex could exist, `d0`: the earlier of `contract.signed_on` and the day of `contract.published_at`, whichever exist. If neither exists, the result is `no_data` (`contract_date_missing`).
7. If any linked Annex is unusable, the result is `no_data` (`annex_value_missing`).
8. If the `annexes` kind is not [fetched completely](#fetched-completely) from `d0` to `D(annexes)`, the result is `no_data` (`annexes_not_fetched`). An Annex Argos hasn't fetched could still raise the value.
9. Otherwise the result is `not_triggered`. A Contract with no Annex at all is `not_triggered` when step 8 passes.

The Annexes are counted from the first one Argos has, not from `contract.value_with_vat`. Argos can't yet tell whether a Contract record fetched after its Annexes shows the value as signed or as changed. The two values are compared by the data-quality check `dq_annex_chain_gap`.

`source` is the last usable Annex's, the one that set `value_now`: its `portal_url` and its snapshot. With no usable Annex, it is the Contract's.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `min_increase_percent` | `20.0` | On 2026-12-12 the deployed database held 69 Annexes, all with an increase percentage. 36 raise the value: 29 by 10% or more, 14 by 20% or more, none by 30% or more. The median raise is 19.7%, the 75th and 90th percentiles are both 20%, and the largest is 29.57%. Raises bunch at exactly 20%, and below 10% they look routine. A cut-off of 20% marks the large end of what is seen (14 of 69 Annexes), and it is inclusive, so the many Annexes at exactly 20% are marked. Because the Contract-level figure chains Annexes, it also catches a run of smaller Annexes that add up past 20%. That 20% and 30% are limits set by the law is a guess to verify. If the law caps some legal grounds at 20%, this default marks the Contracts that reach that cap, which is still worth review. The default rests on about six weeks of Annexes (fetched completely 2026-11-01 to 2026-12-11). Revisit it once the backfill reaches earlier years. |

#### No data

| Reason | en | mk |
|---|---|---|
| `annex_order_unknown` | Annexes to this Contract lack publication dates, so their order is unknown. | Анексите на овој договор немаат датум на објавување, па нивниот редослед не е познат. |
| `contract_date_missing` | The Contract's record gives neither its signing date nor its publication date. | Записот на договорот не го наведува ниту датумот на склучување ниту датумот на објавување. |
| `annex_value_missing` | An Annex to this Contract gives no usable value before or after it. | Анекс на овој договор не наведува употреблива вредност пред или по него. |
| `annexes_not_fetched` | Argos has not yet fetched every Annex published since the Contract was signed. | Argos сѐ уште ги нема преземено сите анекси објавени откако е склучен договорот. |

#### Evidence

| Field | Meaning |
|---|---|
| `contract_id` | `contract.id`. |
| `contract_label` | `contract.contract_number`, or else `contract.subject` in quotation marks. |
| `notice_number` | `contract.notice_number`. |
| `tender_id` | `contract.tender_id`, or null. |
| `is_framework_agreement` | `contract.is_framework_agreement`. Its value is a ceiling. |
| `contract_value_with_vat` | `contract.value_with_vat`, as the Contract record gives it. |
| `value_before`, `value_now` | As in the formula, denars with VAT. |
| `increase_percent` | The value. |
| `largest_single_increase_percent` | The largest `value_increase_percent` among the usable Annexes. |
| `annex_count` | The number of linked Annexes. |
| `annexes` | One item per linked Annex, in formula order: `annex_id`, `published_at`, `old_value_with_vat`, `new_value_with_vat`, `value_increase_percent`, `legal_grounds`, `source`. The Buyer's free-text `reason` is left out, because it could name a person. The Annex page it links to shows it. |
| `annexes_fetched_through` | `D(annexes)`. |

#### Wording

```text
Индикатор за ризик за преглед: по анексите, вредноста на договорот {contract_label} од тендерот со број на оглас {notice_number} е за {increase_percent}% повисока, од {value_before} на {value_now} денари со ДДВ. Argos го означува секое зголемување од {min_increase_percent}% или повеќе. Тоа е повод за преглед, а не заклучок.
```

```text
Risk Indicator for review: after its Annexes, the value of Contract {contract_label} of the Tender with notice number {notice_number} is {increase_percent}% higher, from {value_before} to {value_now} denars with VAT. Argos marks an increase of {min_increase_percent}% or more. This is a prompt for review, not a conclusion.
```

Placeholders: `{contract_label}`, `{notice_number}`, `{increase_percent}`, `{value_before}`, `{value_now}` from the evidence fields, and `{min_increase_percent}` from the parameters.

### repeated_single_bidder

| Field | Value |
|---|---|
| ID | `repeated_single_bidder` |
| Name (en) | Repeated single Bidder at one Buyer |
| Name (mk) | Ист единствен понудувач кај ист договорен орган |
| Scheme Family | Connected Supplier (`connected_supplier`) |
| Level | Buyer–Supplier pair (`buyer_supplier_pair`) |
| Absolute or peer-relative | Absolute |
| Weight in family | `1` |
| Subject and key | A Buyer and a Supplier with a Contract between them, keyed `{buyer_id}:{supplier_id}`. |
| Value | `single_offer_tenders`: the number of distinct Tenders (notice numbers) in the window in which the Supplier won at least one Lot from the Buyer with a single offer. |
| Triggered when | `single_offer_tenders` >= `min_tenders`. |
| Applies to | Pairs whose Supplier [may receive a Risk Score](#suppliers-that-may-receive-a-risk-score) and that have at least one counted Tender in the window (step 3). |
| Data needed | The `single_offer` results; `award.contract_id`, `award.lot_number`; `contract.id`, `contract.notice_number`, `contract.buyer_id`, `contract.supplier_id`, `contract.published_at`, `contract.signed_on`, `contract.tender_id`, `contract.portal_url`, `contract.snapshot_id`; `buyer.name`; `supplier.id`, `supplier.name`, `supplier.is_sole_trader`; `backfill_window` rows of kind `contracts`; `snapshot.fetched_at`, `snapshot.content_hash`. |
| Rolls up to | Its Buyer and its Supplier: 1 if any of their pairs with data is triggered, else 0. |

**Why Connected Supplier and the pair level.** #51 lists this pattern among the conflict-of-interest behaviour indicators. Those hint that a Buyer and a Supplier are connected, which is the Connected Supplier family: the spec's catalogue already puts Supplier concentration in a Buyer's spend there, at pair level. The pattern belongs to the Buyer–Supplier pair, not to any one Tender, so the pair is its level. ADR-0004 likewise puts risk on the Buyer–Supplier pair. Procedural Abuse would count the same Lots a second time in the family where `single_offer` already counts them.

#### Formula

1. **Window.** `window_end` = `D(contracts)`, the day the `contracts` kind is [fetched through](#fetched-completely). `window_start` = `window_end` minus `window_months` calendar months, plus one day. For example, a 24-month window ending 2026-12-11 starts on 2024-12-12. Anchoring the window to the data, not to the run's day, keeps results stable between runs that fetch nothing new.
2. **The pair's Contracts in the window.** These are the `contract` rows with this `buyer_id` and `supplier_id` whose day falls in the window. A Contract's day is the day of `published_at`, or else `signed_on`, because the Contracts list is fetched by publication day. A Contract with neither date is left out; `dq_contract_date_missing` lists it.
3. **The pair's Tenders.** Group those Contracts by `notice_number`: each distinct notice number is one Tender. Several Contracts of one multi-Lot Tender count once. For example, the three single-offer Contracts of one pair at Општина Босилово all come from notice 19037/2026, which is one Tender, not three. For each Tender, take the Lots its pair Contracts cover: the `award` rows of those Contracts, keyed `{notice_number}:{lot_number}`. Look up each Lot's `single_offer` result, leave out the Lots `single_offer` doesn't apply to, and classify the Tender:
   - **single-offer**: at least one of its Lots is `triggered`;
   - **unknown**: none is triggered and at least one is `no_data`;
   - **competed**: all of its Lots are `not_triggered`;
   - **not counted**: no Lot is left. If the pair has no counted Tender in the window, write no result.
4. `single_offer_tenders` = the number of single-offer Tenders; `unknown_tenders` = the number of unknown Tenders.
5. **Triggered** when `single_offer_tenders` >= `min_tenders`, whatever the coverage.
6. Otherwise, if `single_offer_tenders` + `unknown_tenders` >= `min_tenders`, the result is `no_data` (`offer_counts_unknown`): the unknown Tenders could reach the threshold.
7. Otherwise, if the `contracts` kind is not fetched completely from `window_start` to `window_end`, the result is `no_data` (`contracts_not_fetched`). Contracts Argos hasn't fetched could add Tenders.
8. Otherwise the result is `not_triggered`.

**Which Contracts count:**

- **Framework agreements** count once per Tender: the Tender of a framework agreement has one notice number, however many Contract records it yields.
- **The single offer** is attributed to the pair of the Contract that covers the Lot. A triggered Lot has exactly one Supplier (see `single_offer`), so no Lot counts for two pairs.
- **Only the Contract's Supplier** forms the pair: `contract.supplier_id`, the lead of a joint Offer. Members of its joint Offer and its subcontractors don't.
- **Excluded Procedure Type.** Lots of Tenders run under the excluded Procedure Type (negotiation without a published notice) are left out here too, on purpose. Revisit this with #17.

`source` is that of the latest-published Contract among the single-offer Tenders' Contracts. When there is no single-offer Tender, it is that of the pair's latest-published Contract in the window.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `min_tenders` | `3` | "Again and again" means more than twice. Two single-offer Tenders can be one Tender run again after a cancellation, or a purchase repeated once. On 2026-12-12 the deployed database was counted by this entry's definition, before the window and the no-data rules: a Tender counts for a pair when any of the pair's Lots in it had one offer, the Supplier has an ЕМБС or is a Sole Trader, and Tenders of the excluded Procedure Type are left out. 1,488 pairs had 1 such Tender, 68 had 2 and 31 had 3 or more. So a threshold of 3 marks 31 pairs today, and 2 would mark 99. The 31 pairs are 11 Buyers and 23 Suppliers, mostly in hospitals' medicine Tenders with many Lots: at ЈЗУ Градска општа болница „8-ми Септември“ Скопје, one Supplier had 12 such Tenders and another 11. That data is about six weeks fetched completely (2026-11-01 to 2026-12-11) plus some earlier records, and the default rests on those weeks. The counts will grow as the backfill goes back to 2019 and fills the window, so revisit this once the window is fetched completely. |
| `window_months` | `24` | Long enough to see several separate purchases, and short enough that a Buyer–Supplier pair that stopped trading years ago stops counting. A purchase repeated once a year shows up about twice in 24 months, so reaching 3 usually takes more than a yearly routine. Like `min_tenders`, it rests on the six weeks fetched so far. Today the window is far from fetched completely, so a pair below the threshold is "no data" until the backfill covers it. |

#### No data

| Reason | en | mk |
|---|---|---|
| `offer_counts_unknown` | Some of this pair's Tenders lack a usable number of offers, and with them the pair could reach the threshold. | За некои од тендерите на овој пар бројот на понуди не е познат, а со нив парот би можел да го достигне прагот. |
| `contracts_not_fetched` | Argos has not yet fetched every Contract published in the window. | Argos сѐ уште ги нема преземено сите договори објавени во овој период. |

#### Evidence

| Field | Meaning |
|---|---|
| `buyer_id`, `buyer_name` | `buyer.id`, `buyer.name`. |
| `supplier_id`, `supplier_name` | `supplier.id`, `supplier.name`. The Supplier may receive a Risk Score, so it can be named. |
| `is_sole_trader` | `supplier.is_sole_trader`. |
| `window_start`, `window_end` | As in the formula. |
| `contracts_fetched_completely` | Whether the `contracts` kind is fetched completely over the window. |
| `single_offer_tenders`, `unknown_tenders`, `competed_tenders` | The Tender counts. `single_offer_tenders` is the value. |
| `tenders` | One item per single-offer Tender, newest first: `notice_number`, `tender_id` (or null), `single_offer_lots` (the triggered Lot numbers), and `contracts` (`contract_id`, `day`, `source`). |
| `unknown_notice_numbers` | The notice numbers of the unknown Tenders. |

#### Wording

```text
Индикатор за ризик за преглед: од {window_start} до {window_end}, добавувачот {supplier_name} склучи договори со договорниот орган {buyer_name} во {single_offer_tenders} различни тендери, во секој од нив како единствен понудувач за барем еден дел. Argos го означува ова од {min_tenders} тендери нагоре. Тоа е повод за преглед на овој пар договорен орган–добавувач, а не заклучок.
```

```text
Risk Indicator for review: from {window_start} to {window_end}, Supplier {supplier_name} signed Contracts with Buyer {buyer_name} in {single_offer_tenders} different Tenders, in each as the only Bidder for at least one Lot. Argos marks this from {min_tenders} Tenders up. This is a prompt to review this Buyer–Supplier pair, not a conclusion.
```

Placeholders: `{window_start}`, `{window_end}`, `{supplier_name}`, `{buyer_name}`, `{single_offer_tenders}` from the evidence fields, and `{min_tenders}` from the parameters. The Macedonian templates say "договорен орган" for Buyer, as the web catalogue does today. CONTEXT.md lists "contracting authority" under _Avoid_, so this needs a glossary decision.

### Generated signals

The five entries below read **generated demo data**, not data from e-nabavki. The organisers of the AJ HACK allow generated data where the real data isn't available or would take too long to fetch. Restrictive Specification, Collusion, Price Anomaly and most of Connected Supplier need tender documents, every offer, peer prices and ownership records that Argos doesn't have yet. These stand-ins let every Scheme Family be shown and scored until the real indicators of [Later](#later) replace them.

- **Stored apart.** `pipeline/generated.py` writes them to `generated_signal` only, never to a table read from e-nabavki. `uv run python -m pipeline.generated` replaces them and recomputes every result and Risk Score; `--clear` removes them.
- **Labelled.** Each name ends in "(generated)", each sentence says "on generated demo data", each evidence card has `generated` true, and the web app shows a badge on each such card and on the family scores they count for.
- **Conditioned on the real data.** Each figure is drawn from a distribution that leans on the subject's real figures, so that about 5–10% of subjects are marked.
- **Reproducible.** Each subject's figures come from its own random stream, seeded by the run's seed (default `20261212`), the signal and the subject key.
- **The same rules.** Nothing is generated about a Supplier that may not receive a Risk Score (ADR-0001), and a Possible Link is between name keys only (ADR-0004).

### generated_restrictive_requirements

| Field | Value |
|---|---|
| ID | `generated_restrictive_requirements` |
| Name (en) | Narrow technical requirements (generated) |
| Name (mk) | Тесни технички барања (генерирано) |
| Scheme Family | Restrictive Specification (`restrictive_specification`) |
| Level | Lot (`lot`) |
| Absolute or peer-relative | Absolute |
| Weight in family | `1` |
| Subject and key | A Lot of a Tender Argos has (`lot` row), keyed `{notice_number}:{lot_number}`. |
| Value | `requirement_score`: a generated score from 0 to 100 for how far the Lot's technical requirements narrow the field of Bidders (brand names, unusual certificates, references only a few can give). |
| Triggered when | `requirement_score` >= `min_requirement_score`. |
| Applies to | Every Lot of a Tender Argos has. |
| Data needed | `generated_signal` rows of this signal; `lot.tender_id`, `lot.number`, `lot.subject`; `tender.id`, `tender.notice_number`, `tender.portal_url`, `tender.snapshot_id`. To condition the draw: `tender.published_at`, `tender.bid_deadline`, `award.number_of_offers`. |
| Rolls up to | Its Tender, as the share of the Tender's Lots with data that are triggered. Not to its Buyer or Supplier. |

#### Formula

1. Draw `requirement_score` = 50 + 15 × a standard normal draw, plus 10 when the real bid period (`tender.bid_deadline` − `tender.published_at`) is under 8 days, plus 8 when the Lot's real offer count is exactly 1. Round it and keep it between 0 and 100.
2. Draw `brand_name_requirements` from a Poisson distribution with mean max(`requirement_score` − 40, 0) ÷ 15, and `unusual_certificates` with mean max(`requirement_score` − 50, 0) ÷ 20.
3. **Triggered** when `requirement_score` >= `min_requirement_score`, else `not_triggered`.

`source` is the Tender's notice page and its snapshot: it proves the Lot exists, not the generated figures.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `min_requirement_score` | `75` | Marks about 8% of Lots on the local copy of 2026-12-12: the believable share the generator aims for. |

#### No data

None: every generated signal has a value, so a result is `triggered` or `not_triggered`.

| Reason | en | mk |
|---|---|---|

#### Evidence

| Field | Meaning |
|---|---|
| `generated` | Always `true`: the result reads generated demo data. |
| `seed`, `generator_version` | The seed and the generator's version that drew the figures. |
| `notice_number`, `lot_number` | The Lot's Tender's `tender.notice_number`, and `lot.number`. |
| `lot_subject`, `tender_id` | `lot.subject` and `tender.id`, read from e-nabavki. |
| `requirement_score` | The value. Generated. |
| `brand_name_requirements`, `unusual_certificates` | Generated counts that explain the score. |
| `bid_days` | The real bid period in days, from the notice, or null. |
| `offer_count` | The Lot's real number of offers from its Contract records, or null. |

#### Wording

```text
Индикатор за ризик за преглед, врз генерирани демо податоци: техничките барања за дел {lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number} имаат оценка {requirement_score} од 100 за тоа колку го стеснуваат кругот на понудувачи. Argos ја означува оценката од {min_requirement_score} нагоре. Тоа е повод за преглед, а не заклучок.
```

```text
Risk Indicator for review, on generated demo data: the technical requirements of Lot {lot_number} (“{lot_subject}”) of the Tender with notice number {notice_number} score {requirement_score} of 100 for how far they narrow the field of Bidders. Argos marks a score from {min_requirement_score} up. This is a prompt for review, not a conclusion.
```

Placeholders: `{lot_number}`, `{lot_subject}`, `{notice_number}`, `{requirement_score}` from the evidence fields, and `{min_requirement_score}` from the parameters.

### generated_tight_offer_spread

| Field | Value |
|---|---|
| ID | `generated_tight_offer_spread` |
| Name (en) | Tight offer spread (generated) |
| Name (mk) | Мала разлика меѓу понудите (генерирано) |
| Scheme Family | Collusion (`collusion`) |
| Level | Lot (`lot`) |
| Absolute or peer-relative | Absolute |
| Weight in family | `1` |
| Subject and key | A Lot of a Tender Argos has (`lot` row), keyed `{notice_number}:{lot_number}`. |
| Value | `offer_spread_percent`: the generated gap between the Lot's two lowest offers, in percent of the lowest. |
| Triggered when | `offer_spread_percent` <= `max_spread_percent`. |
| Applies to | Every Lot of a Tender Argos has whose real offer count is not exactly 1: 2 or more, or not known. |
| Data needed | `generated_signal` rows of this signal; `lot.tender_id`, `lot.number`, `lot.subject`; `tender.id`, `tender.notice_number`, `tender.portal_url`, `tender.snapshot_id`. To condition the draw: `award.number_of_offers`. |
| Rolls up to | Its Tender, as the share of the Tender's Lots with data that are triggered. Not to its Buyer or Supplier. |

#### Formula

1. `offer_count` is the Lot's real number of offers when its Contract records give one. Otherwise it is generated: 2 plus a Poisson draw with mean 1.5, and `offer_count_is_generated` is true.
2. Draw `offer_spread_percent` from a log-normal distribution with median 6% and log-scale 1.1, divided by √(`offer_count` ÷ 2) so that more offers sit closer together. Round it to two decimals.
3. **Triggered** when `offer_spread_percent` <= `max_spread_percent`, else `not_triggered`.

`source` is the Tender's notice page and its snapshot: it proves the Lot exists, not the generated figures.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `max_spread_percent` | `1.0` | Offers within 1% of each other are unusually close for independent pricing. Marks about 8% of Lots on the local copy of 2026-12-12. |

#### No data

None: every generated signal has a value, so a result is `triggered` or `not_triggered`.

| Reason | en | mk |
|---|---|---|

#### Evidence

| Field | Meaning |
|---|---|
| `generated` | Always `true`: the result reads generated demo data. |
| `seed`, `generator_version` | The seed and the generator's version that drew the figures. |
| `notice_number`, `lot_number` | The Lot's Tender's `tender.notice_number`, and `lot.number`. |
| `lot_subject`, `tender_id` | `lot.subject` and `tender.id`, read from e-nabavki. |
| `offer_spread_percent` | The value. Generated. |
| `offer_count` | The real number of offers, or a generated one. |
| `offer_count_is_generated` | Whether `offer_count` is generated. |

#### Wording

```text
Индикатор за ризик за преглед, врз генерирани демо податоци: за дел {lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number}, двете најниски од {offer_count} понуди се разликуваат само за {offer_spread_percent}%. Argos ја означува разликата до {max_spread_percent}%. Тоа е повод за преглед, а не заклучок.
```

```text
Risk Indicator for review, on generated demo data: for Lot {lot_number} (“{lot_subject}”) of the Tender with notice number {notice_number}, the two lowest of {offer_count} offers differ by only {offer_spread_percent}%. Argos marks a difference of up to {max_spread_percent}%. This is a prompt for review, not a conclusion.
```

Placeholders: `{lot_number}`, `{lot_subject}`, `{notice_number}`, `{offer_count}`, `{offer_spread_percent}` from the evidence fields, and `{max_spread_percent}` from the parameters.

### generated_bidders_stayed_away

| Field | Value |
|---|---|
| ID | `generated_bidders_stayed_away` |
| Name (en) | Regular Bidders stayed away (generated) |
| Name (mk) | Редовните понудувачи изостанаа (генерирано) |
| Scheme Family | Collusion (`collusion`) |
| Level | Lot (`lot`) |
| Absolute or peer-relative | Absolute |
| Weight in family | `1` |
| Subject and key | A Lot of a Tender Argos has (`lot` row), keyed `{notice_number}:{lot_number}`. |
| Value | `regular_bidders_absent`: the generated number of Suppliers that regularly bid in the Lot's market (its CPV division) and did not bid for it. |
| Triggered when | `regular_bidders_absent` >= `min_absent_bidders`. |
| Applies to | Every Lot of a Tender Argos has whose real offer count is exactly 1. |
| Data needed | `generated_signal` rows of this signal; `lot.tender_id`, `lot.number`, `lot.subject`; `tender.id`, `tender.notice_number`, `tender.portal_url`, `tender.snapshot_id`. To condition the draw: `award.number_of_offers`, `tender.cpv_codes`. |
| Rolls up to | Its Tender, as the share of the Tender's Lots with data that are triggered. Not to its Buyer or Supplier. |

#### Formula

1. Draw `regular_bidders_absent` from a Poisson distribution with mean 1, and `regular_bidders` as that plus a Poisson draw with mean 2.
2. **Triggered** when `regular_bidders_absent` >= `min_absent_bidders`, else `not_triggered`.

`source` is the Tender's notice page and its snapshot: it proves the Lot exists, not the generated figures.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `min_absent_bidders` | `3` | One or two absent Bidders is ordinary; three that all stay away from a single-offer Lot hints at bid suppression. Marks about 8% of the single-offer Lots on the local copy of 2026-12-12. |

#### No data

None: every generated signal has a value, so a result is `triggered` or `not_triggered`.

| Reason | en | mk |
|---|---|---|

#### Evidence

| Field | Meaning |
|---|---|
| `generated` | Always `true`: the result reads generated demo data. |
| `seed`, `generator_version` | The seed and the generator's version that drew the figures. |
| `notice_number`, `lot_number` | The Lot's Tender's `tender.notice_number`, and `lot.number`. |
| `lot_subject`, `tender_id` | `lot.subject` and `tender.id`, read from e-nabavki. |
| `regular_bidders`, `regular_bidders_absent` | Generated counts. `regular_bidders_absent` is the value. |
| `cpv_division` | The first two digits of the Tender's main CPV code, read from e-nabavki. |

#### Wording

```text
Индикатор за ризик за преглед, врз генерирани демо податоци: за дел {lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number} е поднесена само една понуда, а {regular_bidders_absent} од {regular_bidders} понудувачи што редовно нудат на овој пазар не понудија. Argos го означува ова од {min_absent_bidders} понудувачи нагоре. Тоа е повод за преглед, а не заклучок.
```

```text
Risk Indicator for review, on generated demo data: Lot {lot_number} (“{lot_subject}”) of the Tender with notice number {notice_number} received one offer, and {regular_bidders_absent} of {regular_bidders} Bidders that regularly bid in this market did not bid. Argos marks this from {min_absent_bidders} Bidders up. This is a prompt for review, not a conclusion.
```

Placeholders: `{lot_number}`, `{lot_subject}`, `{notice_number}`, `{regular_bidders_absent}`, `{regular_bidders}` from the evidence fields, and `{min_absent_bidders}` from the parameters.

### generated_price_deviation

| Field | Value |
|---|---|
| ID | `generated_price_deviation` |
| Name (en) | Price far above peers (generated) |
| Name (mk) | Цена многу над споредливите (генерирано) |
| Scheme Family | Price Anomaly (`price_anomaly`) |
| Level | Lot (`lot`) |
| Absolute or peer-relative | Peer-relative, against a generated peer group of the same CPV division. |
| Weight in family | `1` |
| Subject and key | A Lot of a Tender Argos has (`lot` row), keyed `{notice_number}:{lot_number}`. |
| Value | `deviation_percent`: how far the Lot's price is above a generated median of comparable purchases, in percent. |
| Triggered when | `deviation_percent` >= `min_deviation_percent`. |
| Applies to | Every Lot of a Tender Argos has. |
| Data needed | `generated_signal` rows of this signal; `lot.tender_id`, `lot.number`, `lot.subject`; `tender.id`, `tender.notice_number`, `tender.portal_url`, `tender.snapshot_id`. To condition the draw: `award.lowest_offer`, `award.number_of_offers`, `tender.estimated_value`, `tender.cpv_codes`. |
| Rolls up to | Its Tender, as the share of the Tender's Lots with data that are triggered. Not to its Buyer or Supplier. |

#### Formula

1. `price` is the Lot's real lowest offer from its Contract records when known (`price_basis` `lowest_offer`), else the Tender's estimated value divided by its number of Lots (`estimate`), else null.
2. Draw a ratio from a log-normal distribution with median 1 (1.05 when the real offer count is exactly 1) and log-scale 0.28. `deviation_percent` = (ratio − 1) × 100, rounded to two decimals, and `peer_median_price` = `price` ÷ ratio.
3. Draw `peer_count` as 8 plus a Poisson draw with mean 20.
4. **Triggered** when `deviation_percent` >= `min_deviation_percent`, else `not_triggered`.

`source` is the Tender's notice page and its snapshot: it proves the Lot exists, not the generated figures.

#### Parameters

| Parameter | Default | Reason |
|---|---|---|
| `min_deviation_percent` | `50.0` | Half again above the peer median is far outside ordinary price spread. Marks about 8% of Lots on the local copy of 2026-12-12. |

#### No data

None: every generated signal has a value, so a result is `triggered` or `not_triggered`.

| Reason | en | mk |
|---|---|---|

#### Evidence

| Field | Meaning |
|---|---|
| `generated` | Always `true`: the result reads generated demo data. |
| `seed`, `generator_version` | The seed and the generator's version that drew the figures. |
| `notice_number`, `lot_number` | The Lot's Tender's `tender.notice_number`, and `lot.number`. |
| `lot_subject`, `tender_id` | `lot.subject` and `tender.id`, read from e-nabavki. |
| `deviation_percent` | The value. Generated. |
| `price`, `price_basis` | The real price the deviation is applied to, and where it comes from, or null. |
| `peer_median_price`, `peer_count` | The generated peer group. |
| `cpv_division` | The first two digits of the Tender's main CPV code, read from e-nabavki. |

#### Wording

```text
Индикатор за ризик за преглед, врз генерирани демо податоци: цената на дел {lot_number} („{lot_subject}“) од тендерот со број на оглас {notice_number} е за {deviation_percent}% над медијаната на {peer_count} споредливи набавки. Argos ја означува разликата од {min_deviation_percent}% нагоре. Тоа е повод за преглед, а не заклучок.
```

```text
Risk Indicator for review, on generated demo data: the price of Lot {lot_number} (“{lot_subject}”) of the Tender with notice number {notice_number} is {deviation_percent}% above the median of {peer_count} comparable purchases. Argos marks a difference from {min_deviation_percent}% up. This is a prompt for review, not a conclusion.
```

Placeholders: `{lot_number}`, `{lot_subject}`, `{notice_number}`, `{deviation_percent}`, `{peer_count}` from the evidence fields, and `{min_deviation_percent}` from the parameters.

### generated_possible_link

| Field | Value |
|---|---|
| ID | `generated_possible_link` |
| Name (en) | Possible Link between Buyer and Supplier (generated) |
| Name (mk) | Можна врска меѓу договорниот орган и добавувачот (генерирано) |
| Scheme Family | Connected Supplier (`connected_supplier`) |
| Level | Contract (`contract`) |
| Absolute or peer-relative | Absolute |
| Weight in family | `1` |
| Subject and key | A Contract Argos has (`contract` row), keyed by `contract.id`, whose pair has a generated signal. |
| Value | `name_key_match`: 1 when a generated name key on the Buyer's side (a Contact Person or Signer) matches one on the Supplier's side (an owner or manager), else 0. The signal belongs to the Buyer–Supplier pair, so every Contract of the pair has the same value. |
| Triggered when | the value is 1. |
| Applies to | Contracts whose Supplier [may receive a Risk Score](#suppliers-that-may-receive-a-risk-score). |
| Data needed | `generated_signal` rows of this signal, keyed `{buyer_id}:{supplier_id}`; `contract.id`, `contract.buyer_id`, `contract.supplier_id`, `contract.notice_number`, `contract.contract_number`, `contract.subject`, `contract.tender_id`, `contract.portal_url`, `contract.snapshot_id`; `buyer.name`; `supplier.name`, `supplier.is_sole_trader`. To condition the draw: each Supplier's number of Buyers and each pair's number of Contracts. |
| Rolls up to | Its Tender (`contract.tender_id`, or the Tender with its notice number), as the share of the Tender's Contracts with data that are triggered; and its Buyer and its Supplier, 1 if any of their Contracts with data is triggered, else 0. |

#### Formula

1. For each Buyer–Supplier pair whose Supplier may receive a Risk Score, draw a match with chance 2%, plus 3% when the Supplier has no other Buyer, plus 0.6% per Contract of the pair up to 5.
2. A match gets a generated `name_key` (`nk-` and 8 hex digits), a `buyer_side_role` (`contact_person` or `signer`) and a `supplier_side_role` (`owner` or `manager`). Name keys only, never names (ADR-0004), and only ever a Possible Link.
3. Every Contract of the pair gets a result: **triggered** when the pair has a match, else `not_triggered`.

`source` is the Contract's page and its snapshot: it proves the Contract exists, not the generated match.

#### Parameters

None.

| Parameter | Default | Reason |
|---|---|---|

#### No data

None: every generated signal has a value, so a result is `triggered` or `not_triggered`.

| Reason | en | mk |
|---|---|---|

#### Evidence

| Field | Meaning |
|---|---|
| `generated` | Always `true`: the result reads generated demo data. |
| `seed`, `generator_version` | The seed and the generator's version that drew the figures. |
| `contract_id`, `contract_label` | `contract.id`; `contract.contract_number`, or else `contract.subject` in quotation marks. |
| `notice_number` | `contract.notice_number`. |
| `buyer_id`, `buyer_name` | `buyer.id`, `buyer.name`. |
| `supplier_id`, `supplier_name` | `supplier.id`, `supplier.name`. The Supplier may receive a Risk Score, so it can be named. |
| `name_key_match` | Whether the pair has a generated match. |
| `buyer_side_role`, `supplier_side_role`, `name_key` | The generated match, or null. |
| `pair_contracts` | The pair's real number of Contracts. |

#### Wording

```text
Индикатор за ризик за преглед, врз генерирани демо податоци: клуч на име од страната на договорниот орган {buyer_name} се совпаѓа со клуч на име од страната на добавувачот {supplier_name}, кој го склучи договорот {contract_label} од тендерот со број на оглас {notice_number}. Тоа е само можна врска и повод за преглед на овој пар договорен орган–добавувач, а не заклучок.
```

```text
Risk Indicator for review, on generated demo data: a name key on the side of Buyer {buyer_name} matches a name key on the side of Supplier {supplier_name}, which signed Contract {contract_label} of the Tender with notice number {notice_number}. This is only a Possible Link, and a prompt to review this Buyer–Supplier pair, not a conclusion.
```

Placeholders: `{buyer_name}`, `{supplier_name}`, `{contract_label}`, `{notice_number}` from the evidence fields.

## Scoring

This section is #14's scorer for absolute indicators, and every indicator in this version is absolute. The spec builds family scores from the indicators' peer percentiles and lets absolute indicators contribute fixed weights. Peer percentiles, and how they enter the formula, come with #15.

### Who gets a Risk Score

Risk Scores are given to Tenders, Buyers and Suppliers only (#1, "Unit of analysis"). Lots, Contracts and Buyer–Supplier pairs get indicator results and evidence cards, but no Risk Score of their own. Their results count for the subjects below.

| Indicator | Result level | Counts for | Strength there | Applies there when |
|---|---|---|---|---|
| `single_offer` | Lot | its Tender (see the entry's "Its Tender") | triggered Lots ÷ Lots with data | the Tender has at least one Lot that `single_offer` applies to (its Formula step 2). Each Lot result counts only where the indicator applies to that Lot. |
| `large_annex_increase` | Contract | its Tender: `contract.tender_id` | triggered Contracts ÷ Contracts with data | always |
| `repeated_single_bidder` | pair | its Buyer, and its Supplier | 1 if any pair with data is triggered, else 0 | Buyer: always. Supplier: when it may receive a Risk Score |
| `generated_restrictive_requirements`, `generated_tight_offer_spread`, `generated_bidders_stayed_away`, `generated_price_deviation` | Lot | its Tender | triggered Lots ÷ Lots with data | the Tender has at least one result of it |
| `generated_possible_link` | Contract | its Tender; its Buyer, and its Supplier | Tender: triggered Contracts ÷ Contracts with data. Buyer and Supplier: 1 if any is triggered, else 0 | it has at least one result there |

- **Results without a Tender.** A Contract result whose Contract links to no Tender keeps its result, and so does a Lot result whose Lot has no Tender. Neither counts for any Risk Score until a later run links the Contract to a Tender.
- **No direct roll-up to Buyers or Suppliers.** Lot and Contract results count only for their Tender. A Buyer or Supplier gets a Procedural Abuse score only once a Buyer- or Supplier-level Procedural Abuse indicator exists, such as a peer-relative single-offer rate.
- **Why two roll-up rules.** Lots and Contracts are parts of one Tender, so their share measures how much of the Tender shows the pattern. A Buyer's pairs are separate pairs: one that keeps repeating is the signal, and a share over all the Buyer's Suppliers would dilute it.
- **Strength and coverage.** Results with no data are left out of the strength. An indicator **has data** at a subject when at least one of its results there has data. Its **coverage** there, `c_i`, is the share of its results there that have data: 0 when none has, and 0 when it has no results there at all.
  - Example: a Tender has 10 `lot` rows and Argos has a Contract record for one of them, with a single offer. `single_offer` then has strength 1 at the Tender, but coverage 0.1. The other nine Lots are `no_data` (`no_contract_record`).
- **Natural persons.** No natural person other than a Sole Trader gets a Risk Score (ADR-0001). Buyers are public institutions. A Supplier gets one only when it [may receive a Risk Score](#suppliers-that-may-receive-a-risk-score). Contact Persons, Signers, Document Authors, Beneficial Owners and Public Officials are never subjects.

### Family score

For a subject `X` (a Tender, Buyer or Supplier) and a Scheme Family `F`:

```text
A    = the indicators of F that apply at X (table above)
D    = the indicators in A that have data at X
s_i  = the strength of indicator i at X, from 0 to 1 (table above)
c_i  = the coverage of indicator i at X, from 0 to 1 (above)
w_i  = the indicator's weight in its family

score_F(X)    = 100 × Σ_{i in D} w_i × s_i ÷ Σ_{i in D} w_i       when D is not empty
              = "no data"                                          when D is empty
coverage_F(X) = Σ_{i in A} w_i × c_i ÷ Σ_{i in A} w_i              (0 when D is empty)
```

- A family with no data is shown and stored as "no data" (score null, coverage 0), never as 0.
- An indicator with no data at `X` is left out of both sums of the score. It lowers the coverage, not the score.
- Each result keeps its own binary coverage flag. The shares above are computed from those flags.
- Scores are stored unrounded and shown as whole numbers.

### Composite

The five Scheme Families are `restrictive_specification`, `collusion`, `connected_supplier`, `price_anomaly` and `procedural_abuse`, each with weight 1 by default. The spec lets analysts adjust these weights; that is not part of this version.

```text
composite(X)          = the weighted mean of score_F(X) over the families with a score
                      = "no data" when no family has a score
composite_coverage(X) = the weighted mean of coverage_F(X) over all five families,
                        a family with no data counting 0
```

A family with no data is left out of the composite's mean, not counted as 0. It does lower the composite's coverage.

In this version:

- a Tender can have a score in all five families, four of them from [generated signals](#generated-signals);
- a Buyer or a Supplier can only have a Connected Supplier score, from `repeated_single_bidder` and `generated_possible_link`;
- every score that a generated signal counts for is labelled as resting on generated demo data.

Show the family scores and the coverage next to the composite, never the composite alone.

Until the 24-month window of `repeated_single_bidder` is fetched completely, a Buyer or Supplier has a Connected Supplier score only when one of its pairs is triggered, and that score is 100. Every other Buyer and Supplier shows "no data".

Each `risk_score` row stores its subject, the family or `composite`, the score (null for no data), the coverage, the weights version (`catalogue_version`, `2`) and the run ID.

## Data-quality checks (never scored)

These checks find figures on the portal that disagree with each other. They are not Risk Indicators: they belong to no Scheme Family, have no weight, and never enter a Risk Score or its coverage. Where an indicator's own No data table names the same condition, it is that rule, not the check, that makes the result "no data".

- **Where they are shown:** as a neutral note next to the figures they concern (the Contract's Awards and Annexes on the Tender, Supplier and Buyer pages), and on the evidence card of any result that read the same rows.
- **How they are worded:** they say the published figures don't agree, never more.
- **Contracts left out of the value checks:** a framework agreement, because its value is a ceiling; and a Contract with a Lot whose offers are unit prices, because those offers are prices per unit.

| ID | Level | Rule |
|---|---|---|
| `dq_award_above_highest_offer` | Contract | The Contract is not a framework agreement, and every one of its Awards has a known `highest_offer` and `offers_are_unit_prices` false. Its `value_without_vat` is more than the sum of the Awards' `highest_offer` plus 1.00 per Award. (The spec's example. One example is the Sole Trader fixture: one offer of 3,973 against a Contract of 200,000.) |
| `dq_award_matches_no_offer` | Contract | The same conditions as above, plus: every Award has a known `lowest_offer`, and no Award has `number_of_offers` = 1 with two different offer figures (that is `dq_one_offer_two_prices`). Each Award gives its candidates: its one offer figure when `highest_offer` = `lowest_offer`, else both. The check runs only when at most 12 Awards have two candidates. It fires when no choice of one candidate per Award adds up to `value_without_vat` within 1.00 × the number of Awards. When `dq_award_above_highest_offer` also holds, show only that one. |
| `dq_offer_count_missing` | Award | `number_of_offers` is null or less than 1. |
| `dq_one_offer_two_prices` | Award | `number_of_offers` = 1, but `highest_offer` and `lowest_offer` are both known and differ. |
| `dq_offers_are_unit_prices` | Award | `offers_are_unit_prices` is true: the offer amounts are prices per unit, so price checks skip the Lot. |
| `dq_offer_counts_disagree` | Lot | The Lot's rows (the same notice number and Lot number in several Contract records) give different valid `number_of_offers`. |
| `dq_fewer_offers_than_suppliers` | Lot | The Lot's rows name more distinct Suppliers than the largest valid `number_of_offers`. |
| `dq_bidders_differ_from_offers` | Contract | The record lists at least one party with `bidder.role` = `bidder`. For an undivided Tender (`bidders_exact_per_lot` true), their count differs from its Award's `number_of_offers`. For a divided Tender, their count is less than the largest `number_of_offers` among its Awards. |
| `dq_annex_chain_gap` | Contract | Among its linked Annexes in formula order, an Annex's `old_value_with_vat` differs by more than 1.00 from the previous Annex's `new_value_with_vat`. Or the first Annex's `old_value_with_vat` differs by more than 1.00 from `contract.value_with_vat`. Either an Annex is missing, or the Contract record shows a changed value. |
| `dq_annex_value_missing` | Annex | `old_value_with_vat` or `new_value_with_vat` is null, or `old_value_with_vat` <= 0. |
| `dq_contract_date_missing` | Contract | Both `published_at` and `signed_on` are null. |
| `dq_notice_number_shared` | Tender (notice number) | More than one `tender` row has the notice number. Then none of its Contracts links to a Tender (`pipeline/contracts.py`), and `single_offer` doesn't read those Tenders' `lot` rows. |

## Later

This version holds only the three indicators being built first. The rest of the spec's initial catalogue (#1, "Initial indicator catalogue") and the rest of #51's conflict-of-interest list come later, in this document, before they are coded. That includes:

- the peer-relative `annex_inflation` (#17, with Peer Groups #15);
- short bid deadlines;
- Contract values just under a threshold, and threshold splitting;
- cover bidding and tight offer spreads;
- Supplier concentration in a Buyer's spend;
- one Supplier winning most Tenders run by one Contact Person, through Name Keys (ADR-0004), with risk on the pair;
- a Buyer-side name matching a Supplier-side name, through Name Keys and only ever as a Possible Link;
- a Public Official in office at the Buyer, as a Possible Link;
- declared holdings and income payers.

#51 stays open until every one of them has an entry here.
