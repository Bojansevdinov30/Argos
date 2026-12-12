# Ties between people are modelled now and shown only on synthetic data

Hidden links between a Buyer and a Supplier usually run through people who appear in no public record: an employee who is not an owner, or a relative. Who works where is held by the Central Registry and the Employment Service Agency. Who is whose parent, spouse or sibling is held by the civil registry, addresses by the Ministry of Interior, and schooling by the Ministry of Education. Only oversight institutions with legal powers can read these registries. Argos models the Ties between people now, and on 2026-12-12 it shows them only on a synthetic world: the Institutional sandbox at /sandbox.

The model:

- A person is joined across registries by a **Person Key**, a keyed hash of their personal ID number (ЕМБГ), never by name. Two people who share a name stay two people, and Argos lists them as namesakes. The ID number itself is not kept beyond the join (ADR-0004's reasoning).
- Parents, spouse, address and school are **Ties** between people, not fields on a person: parent, spouse, sibling, same address, same secondary-school year and same faculty year. Each Tie kind has a weight for how close it makes two people.
- **Connected Supplier** fires on a Buyer–Supplier pair with Contracts when a path of at most three Ties joins someone on the Buyer's side (head, procurement officer, evaluation committee) to someone on the Supplier's side (owner, director, manager, employee). The path's strength is the product of its weights. The risk sits on the pair, never on a person (ADR-0001).
- The same paths between two Bidders of one Tender hint at coordinated bidding (the Collusion Scheme Family).
- The sandbox page goes from a list of companies, to the Tenders one company bid in, to a graph of one Tender: its Buyer, its Bidders and only the people on the paths between them.

We rejected two alternatives:

- **Synthetic people attached to real Buyers and Suppliers:** the demo link is public, and "the director of a real company is the cousin of a real official" reads as an accusation even when marked as made up.
- **Waiting for real registry access before building any of it:** the model, the indicator and its tests can be written and checked on synthetic data, so the work is ready when an institution runs Argos.

## Consequences

- The sandbox's institutions, companies, people, addresses and schools are all made up. Every synthetic ID number has a deliberately wrong check digit, so none can be a real person's.
- The sandbox is computed in memory from a fixed seed (`pipeline/sandbox`). It writes nothing to the database.
- `pipeline/sandbox/links.py` takes plain records, so the same code can run on registry data in the Institutional View once an institution has a legal basis to supply it. That step needs legal advice, a data-protection review and an access log for every lookup.
- The weights are judgement calls, not fitted values. Upheld cases (ADR-0003) can test them later.
