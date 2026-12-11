# Snapshot bodies past the database budget are kept in a local store

The backfill (#5) fetches every record kind from 2019 on. Its raw responses outgrow Supabase's free plan, which holds 500 MB and turns read-only past that. A read-only database would also stop the deployed app's sessions and the pipeline. So once the database passes a budget, the snapshot log (ADR-0002) stores new entries without their response bodies. The bodies go to a content-addressed store on the machine running the backfill: one gzip file per body, named by its SHA-256. Each entry's request, fetch time, content hash, entry hash and link to the entry before it stay in Postgres. The chain is unchanged, because the content hash covers the body wherever it lives. On Supabase the backfill starts keeping bodies locally at 350 MB and stops at 450 MB, leaving room for the core tables.

We rejected these alternatives:
- **Storing only the hashes and dropping the bodies.** The hashes would prove nothing without the responses they hash, and the pipeline could never re-read them.
- **A paid Supabase plan.** It costs money that nobody has agreed to spend before the demo. If someone does, copying the local bodies into the database is mechanical, because each file's name says which entries it belongs to.
- **Supabase Storage or another object store.** Supabase's free Storage holds only 1 GB, and it would be one more service to set up and pay for.
- **Letting the deployed service read the local store through a tunnel.** The service never reads bodies, only the core tables and each snapshot's hashes and fetch time. A tunnel would expose a home machine to the internet, and the demo would depend on that machine staying on, for no gain.

## Consequences

- The machine with the store holds the only copy of those bodies. `data/` is git-ignored, so back up `data/snapshots/` (or the folder in `ARGOS_LOCAL_SNAPSHOTS`) separately. Without it, `check-chain` names the entries whose bodies are missing. Their hashes still stand, but nothing can be re-read from them.
- The pipeline must run where the store is. Elsewhere it stops and names the variable to set. `check-chain` runs anywhere. It checks every link and entry hash, because these hold the content hash, not the body. It reports the bodies it couldn't check separately from a broken link.
- A feature in the deployed service that would read a raw body must instead read what the pipeline put into the core tables. One example is the Institutional View showing a Contact Person's name (ADR-0004). The alternative is to move the bodies first to storage the service can reach.
- The pipeline reads bodies that are still in Supabase over the network, and Supabase's free plan meters egress (5 GB a month). Normalise in batches, not again and again from scratch.
