# Contact Persons, Signers and Document Authors are kept only as Name Keys

Hidden links between a Buyer and a Supplier usually run through people. Examples are the Buyer's Contact Person on a notice, the people who sign Offers and Contracts, and the author of a specification file. To find these links we need to see when the same name appears on both sides. Issue #1 promised that contact-person names are never stored. We keep a narrower form of that promise: Contact Persons, Signers and Document Authors are stored only as Name Keys, never as names.

We rejected two alternatives:
- **Storing the names in clear text** would put personal data about people who never receive a Risk Score into every core table, export and backup.
- **Not using these names at all** would leave only behaviour indicators. Those can show that a Buyer–Supplier relationship looks wrong, but not who connects the two sides.

## Consequences

- Equal Name Keys are always a Possible Link, shown with how rare the name is. Risk goes on the Buyer–Supplier pair, never on the person (ADR-0001).
- The name itself stays only where it already is: in the raw portal response in the snapshot log (ADR-0002), and on the public portal page that the evidence links to. The Institutional View may show it by reading the raw snapshot. The Public View never does.
- The secret behind the Name Keys must stay out of the database and out of git. With it, the small space of real names could be reversed. Changing the secret means recomputing every Name Key.
- Names have to be normalised before they become Name Keys (one script, letter case, punctuation, word order). Otherwise one person gets two keys and real links are missed.
- Public Officials and Beneficial Owners keep their names, as the spec says. They also get Name Keys, so they join the same matching.
