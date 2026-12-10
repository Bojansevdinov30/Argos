# Hash-chained snapshot log instead of a blockchain

Argos began from a project README that promised Ethereum smart contracts and IPFS. We record tamper-evidence instead in an append-only snapshot log in Postgres. Every raw portal response we ingest is stored with its content hash and the hash of the previous entry, and the chain head can optionally be timestamped externally with OpenTimestamps. The threat is that Buyers or the portal can silently change or remove published documents. A hash chain proves what we saw and when, at no cost, and nobody has to run or pay for a chain. Smart contracts would add gas costs, key management and a public ledger of possibly sensitive data, and would prove nothing more about the portal's original content than the log does.

## Consequences

- Snapshots are never updated or deleted. Corrections become new entries that point to the entry they supersede.
- If a demo needs a public anchor on a real chain, publish only the periodic chain-head hash, never the data itself.
