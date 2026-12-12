# Argos

Argos ranks public procurement in North Macedonia for review. It computes Risk Indicators and Risk Scores from the e-nabavki portal's data, with evidence for each. It reports risk, never corruption. [CONTEXT.md](CONTEXT.md) has the vocabulary and [docs/adr/](docs/adr/) the decisions every change must respect.

The first demo runs behind one shared access code and is hidden from search engines.

## Repository layout

| Area | What lives there |
|---|---|
| `scraper/` | Fetches raw responses from e-nabavki and the other public sources into the snapshot log. |
| `pipeline/` | Turns snapshots into core tables, Risk Indicators and Risk Scores, the ML included. |
| `api/` | The FastAPI web service: the JSON API under `/api`, the access gate, and the built web app. |
| `web/` | The React (Vite) app. Its UI text lives in `web/src/locales/`. |
| `db/` | The shared Postgres schema (`db/schema.py`) and its Alembic migrations (`db/migrations/`). |
| `tests/` | Seam 1 (pipeline → database), Seam 2 (API → JSON), browser smoke tests and the guards. |
| `docs/` | Architecture decision records and notes for agents. |
| `data/` | Local raw data. Git-ignored: raw data never goes into the repo. |

## Set up

You need:

- [uv](https://docs.astral.sh/uv/) for Python. It installs Python 3.12, pinned in `.python-version` because the ML stack supports it.
- Node.js 24.
- PostgreSQL 17, the version Supabase runs. Use a local service, or a container: `docker run -d --name argos-postgres -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:17`.

Then, from the repo root:

```sh
uv sync                              # Python dependencies, into .venv
npm ci --prefix web                  # web dependencies
uv run playwright install chromium   # the browser for the smoke tests
cp .env.example .env                 # then fill it in
```

`.env` is git-ignored. It holds:

| Variable | What it is |
|---|---|
| `DATABASE_URL` | The app's database, e.g. `postgresql://postgres:<password>@localhost:5432/argos`. Create it once with `createdb argos`. |
| `ARGOS_ACCESS_CODE` | The code visitors type at the gate. Share it outside git. |
| `ARGOS_SESSION_SECRET` | Signs the session cookies: at least 32 random characters, e.g. from `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`. |
| `TEST_DATABASE_URL` | Optional. The Postgres server the tests create their throwaway databases on. It defaults to `DATABASE_URL`'s server. |

Changing the access code or the session secret ends every session.

## Run the app

```sh
uv run alembic upgrade head      # bring the database schema up to date
npm run build --prefix web       # build the web app into web/dist
uv run uvicorn --factory api.app:create_app --reload
```

Open <http://localhost:8000>. The gate asks for the access code, then shows the home page: the Tenders, Buyers and Suppliers with the highest Risk Scores. Once you're past the gate, the API's interactive docs are at <http://localhost:8000/api/docs>. Run the pipeline once with `uv run python -m pipeline`.

To work on the UI with hot reload, keep uvicorn running, also run `npm run dev --prefix web`, and open <http://localhost:5173/gate>. The Vite dev server passes `/api` requests on to uvicorn. It doesn't guard pages the way the real service does, so check the gate itself on port 8000.

## Fetch data from e-nabavki

```sh
uv run python -m scraper backfill 2019-01-01 2026-12-11   # every record kind, newest first, for up to 4 hours
uv run python -m scraper progress                         # fetched and remaining, per kind and year
uv run python -m scraper notices 2026-12-01 2026-12-07    # just the notices of a window, then the pipeline
uv run python -m scraper check-chain                      # verify the snapshot log's hash chain
uv run python -m pipeline                                 # snapshots to core tables, Risk Indicators and Risk Scores
```

`backfill` fetches every record kind published in the range into the snapshot log: notices, award decisions, completed procedures, Contracts, Direct Purchases, Annexes, realized Contracts, cancellations, appeals and negative references. It works newest first: the current period (2023 on) month by month backwards, then the archive years 2022 back to 2019. For those, it switches the portal's archive year the way the portal's own page does. Beneficial Owners come with each Contract's detail record, so they take no requests of their own. It stores raw responses only. The pipeline turns them into core tables, and so far it reads notices, Contracts, Direct Purchases, Annexes, realized Contracts and cancellations: the other kinds wait in the log for their own normalisers. The other options are in `uv run python -m scraper backfill --help`.

After the core tables, each pipeline run computes every Risk Indicator of the code catalogue (`pipeline/catalogue.py`, which must match [docs/indicator-catalogue.md](docs/indicator-catalogue.md)) into `indicator_result`, and the Risk Scores of Tenders, Buyers and Suppliers into `risk_score`. So far there are three: `single_offer` (Lots) and `large_annex_increase` (Contracts), which count for their Tender, and `repeated_single_bidder` (Buyer–Supplier pairs), which counts for its Buyer and Supplier. Coverage rules that need to know what was fetched completely read `backfill_window`. Only the latest run's results and scores are kept: a run replaces them in the same transaction that writes the core tables, so the app never shows half a run. A result keeps its figures and the ids of the snapshots they were read from; the API adds each snapshot's fetch time and hash, and renders the sentence from the code catalogue.

It asks for as little as it can:

- It reads each list in pages as long as the portal answers within 10 seconds, as measured into `scraper/page_lengths.json`. In December 2026 that was a whole month in one page for every kind but award decisions. `uv run python -m scraper measure-page-lengths` measures them again over the last complete month, the longest window a backfill asks for.
- It asks for a detail record only where the list row lacks what Argos needs. Notices, Contracts, Annexes, realized Contracts and the framework agreements among Direct Purchases have one. The other kinds come from their lists alone.
- It skips the detail records already in the log and the months a run already finished. So a run that stops resumes where it left off, without storing anything twice. Run the same command again.

It stops starting requests after `--max-hours` (default 4). It stops at once when the portal objects, and says where. Either way it prints what it fetched and what remains, as `progress` does, and keeps everything it fetched.

The snapshot log is append-only: the database refuses to change or delete an entry. A response that differs from the one already stored for the same request becomes a new entry that supersedes the old one. A response that says the same is not stored again. For JSON, "the same" means the same values in any order of keys and list items, because the portal reorders a notice's criteria between requests. `check-chain` recomputes every entry's hashes and links, and names the first broken link.

`notices` fetches only the notices (Tenders) published in the window, both days included, then runs the pipeline, which turns them into Buyers, Tenders and Lots. A Tender's page is then at `/tenders/<the portal's id for it>`. The portal filters its lists by publication date. So a record that changes later, for example when a deadline is extended, is fetched again only when a window containing its publication date is fetched again.

### When the database is full

Supabase's free plan holds 500 MB and turns read-only past that. When `DATABASE_URL` points at Supabase, `backfill` therefore keeps the response bodies of new entries out of the database once it holds 350 MB, and stops at 450 MB (`--keep-locally-from-mb`, `--stop-at-mb`). Only the bodies leave. Each entry's request, time, hashes and place in the chain stay in the database. The bodies go to a local snapshot store on the machine running the backfill: `data/snapshots/` by default, or the folder in `ARGOS_LOCAL_SNAPSHOTS`. The store holds one gzip file per body, named by its content hash. Against any other database, nothing goes local unless you pass those options.

The pipeline and `check-chain` read bodies from the store where the database has none. Run the pipeline on the machine that has the store: elsewhere it stops and names the entry whose body is missing. Elsewhere `check-chain` still checks every link and entry hash, which don't need the bodies. It then says which bodies it couldn't check, and exits with code 2. The deployed app never reads bodies, only the core tables the pipeline fills, so Render needs no access to your machine. `data/` is git-ignored: back up `data/snapshots/` yourself, because it holds the only copy of those bodies. ADR-0005 has the reasons.

### Politeness

- One rate ceiling covers every connection together: `--max-rate`, in requests per second, default 5, over up to `--connections` at once, default 4. This replaces the spec's limit of one request every 2 seconds, so the data is ready for the demo on 13 December 2026. `notices` uses one connection.
- The rate starts at one request per second and rises to the ceiling while answers stay healthy. A server error, a network error or an answer slower than 10 seconds halves it.
- Its client name is generic, and nothing it sends identifies a person.
- It stops without retrying on a Cloudflare challenge, a 403, a 429 or any other unexpected answer. It also stops after repeated errors (5xx or network): three in a row on one request, or ten among its last hundred requests. It never works around a block: no proxies, no IP rotation.

## Test

```sh
uv run pytest                      # everything
uv run pytest -m "not browser"     # everything but the browser smoke tests
uv run pytest tests/seam2          # one area
```

The full run needs the local Postgres, the built web app (`npm run build --prefix web`) and Chromium. Each run creates a throwaway database named `argos_test_…` on the Postgres server, migrates it, and drops it at the end. Runs never share state or leave databases behind. Tests never mock the database and never hit live websites.

- **Seam 1, the pipeline** (`tests/seam1/`, `tests/test_migrations.py`): run the pipeline, then check the database state it leaves. The migrations must build an empty database and take it down again, match `db/schema.py`, and enable row level security on every table.
- **Seam 2, the API** (`tests/seam2/`): HTTP requests to the app, checking the JSON that comes back. It covers the access gate, the pages, the noindex header, the meta endpoints, the Tender, Supplier and Buyer details with their Risk Scores and evidence cards, search, and the ranked lists (`/api/rankings/tenders`, `buyers` and `suppliers`): their order and its tie-breaks, the family sort, paging, and the Risk Indicator counts that explain each score.
- **Browser smoke tests** (`tests/browser/`): Chromium against the built app. Every test runs at phone and desktop size. The screen it ends on must pass an axe accessibility check (no serious violations) and fit the screen without sideways scrolling. They cover the gate, the language switcher, the home page's ranked lists (switching lists, paging, sorting by a Scheme Family), search, and the Tender, Supplier and Buyer pages with their evidence cards.
- **The portal client** (`tests/test_portal_client.py`, `tests/test_page_lengths.py`): the rate ceiling, the adaptive rate, the stop rules and the archive years, against a fake portal on a virtual clock.
- **The backfill** (`tests/seam1/test_backfill*.py`): newest-first order, resuming, progress, the time limit and the database budget, against a fake portal on a virtual clock.
- **The recordings** (`tests/test_recordings.py`): one for every record kind, made by the very requests Argos sends, with no personal data left in them.
- **Guards**: the wording guard (`tests/test_wording.py`), the catalogue check (`tests/test_catalogues.py`), and the indicator catalogue check (`tests/test_indicator_catalogue.py`): the code catalogue against `docs/indicator-catalogue.md`, and its wording against the wording guard.

The pipeline, API and browser tests fill the database from recorded portal responses in `tests/fixtures/e_nabavki/`. There is one folder per record kind. These are real responses with contact persons, Beneficial Owners and other personal data masked, and tests replay them through `tests/support/portal.py`. To re-record some on purpose, run `uv run python -m tests.fixtures.record_e_nabavki notices contracts`. With no kinds named it records them all, in about 25 requests to the live portal. The recorder masks every personal field and refuses to write a file in which a personal value survived. Then update the tests' expected values. `tests/fixtures/e_nabavki/contract-cases/`, `direct-purchase-cases/`, `annex-cases/`, `realized-contract-cases/`, `cancellation-cases/` and `notice-cases/` hold records chosen for the cases the pipeline must handle (see each folder's `cases.json`). They were copied, masked the same way, from a snapshot log an earlier backfill filled, by `uv run python -m tests.fixtures.copy_from_log [SET ...]`, which sends nothing to the portal and writes nothing to that database.

CI runs the tests and these lint and type checks on every pull request. Run them before you push:

```sh
uv run ruff check . && uv run ruff format --check . && uv run mypy
npm run lint --prefix web && npm run build --prefix web
```

## Add or translate a UI string

All UI text lives in the message catalogues in `web/src/locales/`: `mk.json` (Macedonian), `en.json` (English) and `sq.json` (Albanian). Macedonian is the default language, and the other catalogues translate it.

1. Add the Macedonian text to `mk.json`, under a key named for its screen and its job, e.g. `"gate": { "codeLabel": "Код за пристап" }`.
2. Use it in a component through `t`:

   ```tsx
   const { t } = useTranslation()
   return <label htmlFor="access-code">{t('gate.codeLabel')}</label>
   ```

   Keys are type-checked against `mk.json`, so a typo fails the build. Text written straight into JSX, or into `alt`, `title`, `placeholder` or `aria-label`, fails the lint.
3. Add the English text under the same key in `en.json`. CI fails while a Macedonian key is missing in English.
4. Albanian can wait. The test summary lists the keys still missing from `sq.json`, without failing. The language switcher offers a language once its catalogue has every Macedonian string.

Argos reports Risk Indicators, never verdicts (ADR-0001). The wording guard fails the build when a catalogue or an API response says "corruption", "fraud" or "violation", or their Macedonian or Albanian equivalents ("корупција", "измама", "прекршок" and so on). Reword with "Risk Indicator", "risk" or "for review".

## Change the database schema

Every lane shares the schema, so change it only through a migration.

1. Change the tables in `db/schema.py`.
2. With your database at head, run `uv run alembic revision --autogenerate -m "what changed"`. Read the migration it writes, and fix it.
3. In the migration, enable row level security on every new table: `op.execute("alter table <name> enable row level security")`. Supabase exposes the `public` schema through its Data API, and RLS without policies closes it. Argos connects as the tables' owner, so RLS doesn't restrict Argos itself.
4. Run `uv run pytest tests/test_migrations.py`. It checks that the migrations match `db/schema.py`, downgrade cleanly and enable RLS on every table.

## Deploy

Deployment to Render and Supabase is #3. On Render, Argos is a Python web service with these settings:

| Setting | Value |
| --- | --- |
| Build command | `uv sync --locked --no-dev && npm ci --prefix web && npm run build --prefix web` |
| Start command | `.venv/bin/alembic upgrade head && .venv/bin/uvicorn --factory api.app:create_app --host 0.0.0.0 --port $PORT` |
| Health check path | `/gate` |

Render installs uv by itself, because the repo has `uv.lock`. It takes the Python version from `.python-version` and the Node version from `.node-version`. The start command runs the virtual environment's programs directly, because `uv run` would install the dev dependencies on every start.

Set these environment variables on the service:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | The Session pooler connection string from Supabase's Connect dialog. Supabase's direct connection is IPv6 only, unless you pay for its IPv4 add-on. The transaction pooler works too, because Argos never prepares statements. |
| `ARGOS_ACCESS_CODE`, `ARGOS_SESSION_SECRET` | New values for production. Don't reuse your local ones. |
| `FORWARDED_ALLOW_IPS` | `*`. Render's proxy terminates TLS, and this setting lets uvicorn see that the request came over HTTPS. Then the session cookie is marked `Secure`. |
