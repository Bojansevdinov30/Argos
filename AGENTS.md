# Argos

## Agent skills

### Issue tracker

Issues live in GitHub Issues for Bojansevdinov30/Argos, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Supabase

The Supabase agent skills are pinned in `skills-lock.json`. Restore them with `npx skills install` on a fresh clone. The Supabase MCP server in `.mcp.json` is read-only, so change the database schema through Alembic migrations.
