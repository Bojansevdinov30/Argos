# Argos

A platform that surfaces corruption risk in North Macedonian public procurement, for institutions and the public. It reports risk, never corruption itself.

## Language

### Output

**Risk Indicator**:
A specific, checkable pattern in procurement data that is associated with corruption risk. It is a prompt for human review, never evidence of wrongdoing.
_Avoid_: Red flag, violation, corruption signal, detection

**Risk Score**:
An explainable combination of Risk Indicators for one subject, given per Scheme Family and as a composite. It ranks subjects for review and is not a probability of corruption.
_Avoid_: Corruption score, corruption probability, corruption level

**Scheme Family**:
A group of Risk Indicators that hint at the same kind of scheme. The families are Restrictive Specification, Collusion, Connected Supplier, Price Anomaly and Procedural Abuse.
_Avoid_: Category, risk type

### Procurement

**Tender**:
One procurement run, published under a notice number. It may be divided into Lots and yields one or more Contracts.
_Avoid_: Procurement process, notice, procedure

**Procedure Type**:
The legal method by which a Tender is run, such as small-value procurement, simplified open, open, or negotiated without publication.
_Avoid_: Procedure (on its own), process type

**Lot**:
A separately awarded part of a Tender. A Tender that is not divided has exactly one Lot.
_Avoid_: Part, item

**Offer**:
One Bidder's priced submission for one Lot.
_Avoid_: Bid (as a noun for the document), quote

**Award**:
The decision that selects a Supplier for a Lot.
_Avoid_: Winner decision, selection

**Contract**:
The agreement a Buyer and a Supplier sign after one or more Awards. One Contract may cover several Lots.
_Avoid_: Agreement, deal

**Annex**:
A change to a signed Contract's value, duration or terms.
_Avoid_: Amendment, contract change

**Direct Purchase**:
A purchase below the threshold at which the procurement law applies, which a Buyer reports quarterly. It has no notice, Offers or Lots, and it is not a Tender.
_Avoid_: Small contract, evidence contract, quarterly contract

### Analysis

**Intra-tender analysis**:
Analysis inside one Tender: its documents, Lots, Offers, prices, Procedure Type and timing, and its Contracts.
_Avoid_: Document analysis, bid analysis

**Inter-entity analysis**:
Analysis across Buyers, Suppliers and, when available, their owners, treated as a graph of relationships.
_Avoid_: Network analysis, graph analysis

**Peer Group**:
The set of comparable Tenders that a Risk Indicator is measured against. It is defined by what is bought, how, how big, who buys and when.
_Avoid_: Benchmark group, cohort, segment

**Possible Link**:
A connection between parties that rests only on matching names. It is shown as a lead to check, never as a fact.
_Avoid_: Match, connection (unqualified), relationship

**Verified Link**:
A connection between parties confirmed by an official registry record.
_Avoid_: Confirmed match, proven connection

**Tie**:
A relationship between two natural persons recorded in an official registry: parent, spouse, sibling, same address, same secondary-school year or same faculty year. Each kind has a weight for how close it makes the two people. Ties join people, never score them.
_Avoid_: Connection, relation (unqualified), acquaintance

**Person Key**:
A keyed hash of a person's personal ID number (ЕМБГ) that joins their records across registries. Unlike a Name Key, two equal Person Keys are the same person.
_Avoid_: EMBG hash, person ID

**Name Key**:
A stand-in for a person's name that shows when the same name appears in two places, without revealing the name. Equal Name Keys are only ever a Possible Link.
_Avoid_: Name hash, person ID

### Parties

**Buyer**:
The public institution that runs a Tender and signs its Contracts.
_Avoid_: Contracting authority, contracting institution, procuring entity

**Bidder**:
A company that submitted an Offer in a Tender, whether it won or lost.
_Avoid_: Participant, offerer, applicant

**Supplier**:
A Bidder that wins an Award and signs a Contract with a Buyer.
_Avoid_: Vendor, operator, winner

**Sole Trader**:
A Supplier that is legally a natural person trading in their own name. It is treated as a Supplier in every respect, including its Risk Score.
_Avoid_: Natural-person supplier, individual

**Company Group**:
Suppliers or Bidders under common ownership or control. A Company Group is a Possible Link until a registry record makes it a Verified Link.
_Avoid_: Holding, conglomerate, related companies, parent/child companies

**Beneficial Owner**:
A natural person recorded as ultimately owning or controlling a Supplier. They appear in the graph but never receive a Risk Score.
_Avoid_: Owner (on its own), shareholder, founder

**Public Official**:
A person listed in the anti-corruption commission's register of elected and appointed persons. They appear only through Possible Links and never receive a Risk Score.
_Avoid_: Politician, PEP, functionary

**Contact Person**:
The Buyer's employee named on a notice as the person to contact about a Tender. A natural person: kept only as a Name Key and never given a Risk Score.
_Avoid_: Procurement officer (on its own), responsible person

**Signer**:
A person whose digital signature is on an Offer or a Contract, for a Supplier or a Buyer. Kept only as a Name Key and never given a Risk Score.
_Avoid_: Representative, authorised person

**Document Author**:
The person a published document's file properties name as its author or last editor. Kept only as a Name Key and never given a Risk Score.
_Avoid_: Creator, editor, uploader

### Audiences

**Public View**:
The part of Argos open to anyone. It shows Risk Indicators for Tenders, Contracts, Buyers and Suppliers, always worded as indicators and never as accusations.
_Avoid_: Public portal, citizen mode

**Institutional View**:
The authenticated part of Argos for oversight institutions. It is the only place where links to natural persons (Beneficial Owners, Public Officials) appear. No natural person other than a Sole Trader ever receives a Risk Score.
_Avoid_: Admin view, internal mode

**Institutional sandbox**:
A page that shows what the Institutional View would do with registry data on people, on a world that is entirely made up. No real Buyer, Supplier or person is ever in it (ADR-0006).
_Avoid_: Demo data, test mode, mock

### Prevention

**Tender Pre-check**:
A pre-publication review in which a Buyer submits draft tender documentation and receives Risk Indicators before it goes live.
_Avoid_: Validator, tender scanner
