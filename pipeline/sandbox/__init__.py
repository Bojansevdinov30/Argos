"""The Institutional sandbox: a synthetic world of people around Buyers and Suppliers.

Argos cannot see who works at a company, or who is whose relative: that data is held by
registries only an oversight institution may read (see the hidden-employee gap note). The
sandbox shows what Argos would do with it, on made-up data only:

- `world` builds the synthetic Buyers, Suppliers, people, their roles, their ties (parent,
  spouse, sibling, same address, same school class, same faculty class) and the Awards.
- `links` finds the Connected Supplier indicator: Buyer–Supplier pairs with Awards whose
  people are joined by a short path of ties. It works on any such records, synthetic or real.

Nothing in the sandbox is attached to a real Buyer, Supplier or person (ADR-0001).
"""
