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

Open <http://localhost:8000>. The gate asks for the access code, then shows the app. Once you're past the gate, the API's interactive docs are at <http://localhost:8000/api/docs>. Run the pipeline once with `uv run python -m pipeline`.

To work on the UI with hot reload, keep uvicorn running, also run `npm run dev --prefix web`, and open <http://localhost:5173/gate>. The Vite dev server passes `/api` requests on to uvicorn. It doesn't guard pages the way the real service does, so check the gate itself on port 8000.

## Fetch data from e-nabavki

```sh
uv run python -m scraper notices 2026-12-01 2026-12-07   # fetch a window, then run the pipeline
uv run python -m scraper check-chain                     # verify the snapshot log's hash chain
```

`notices` fetches the notices (Tenders) published in the window, both days included. It stores every list page and every notice's detail record, unchanged, in the snapshot log (ADR-0002), then runs the pipeline, which turns them into Buyers, Tenders and Lots. A Tender's page is then at `/tenders/<the portal's id for it>`. The portal filters its notices list by publication date only. So a notice that changes later, for example when its deadline is extended, is fetched again only when a window containing its publication date is fetched again.

The snapshot log is append-only: the database refuses to change or delete an entry. A response that differs from the one already stored for the same request becomes a new entry that supersedes the old one. A response that says the same is not stored again. For JSON, "the same" means the same values in any order of keys and list items, because the portal reorders a notice's criteria between requests. `check-chain` recomputes every entry's hashes and links, and names the first broken link.

The client is polite to the portal:

- It makes one request at a time, under a rate ceiling: `--max-rate`, in requests per second, default 5. This replaces the spec's limit of one request every 2 seconds, so the data is ready for the demo on 13 December 2026.
- Its client name is generic, and nothing it sends identifies a person.
- It stops without retrying on a Cloudflare challenge, a 403, a 429 or any other unexpected answer. It also stops after repeated errors (5xx or network): three in a row, or ten in one run. It never works around a block: no proxies, no IP rotation.

When it stops, it says where. What it fetched before then stays in the log, and the pipeline doesn't run.

## Test

```sh
uv run pytest                      # everything
uv run pytest -m "not browser"     # everything but the browser smoke tests
uv run pytest tests/seam2          # one area
```

The full run needs the local Postgres, the built web app (`npm run build --prefix web`) and Chromium. Each run creates a throwaway database named `argos_test_…` on the Postgres server, migrates it, and drops it at the end. Runs never share state or leave databases behind. Tests never mock the database and never hit live websites.

- **Seam 1, the pipeline** (`tests/seam1/`, `tests/test_migrations.py`): run the pipeline, then check the database state it leaves. The migrations must build an empty database and take it down again, match `db/schema.py`, and enable row level security on every table.
- **Seam 2, the API** (`tests/seam2/`): HTTP requests to the app, checking the JSON that comes back. It covers the access gate, the pages, the noindex header, the meta endpoints and the Tender detail.
- **Browser smoke tests** (`tests/browser/`): Chromium against the built app. Every test runs at phone and desktop size. The screen it ends on must pass an axe accessibility check (no serious violations) and fit the screen without sideways scrolling.
- **The portal client** (`tests/test_portal_client.py`): the rate ceiling and the stop rules, against a fake portal and a fake clock.
- **Guards**: the wording guard (`tests/test_wording.py`) and the catalogue check (`tests/test_catalogues.py`).

The pipeline, API and browser tests fill the database from recorded portal responses in `tests/fixtures/e_nabavki/`. These are real responses with contact persons and other personal data masked, and tests replay them through `tests/support/portal.py`. To re-record them on purpose, which takes six requests to the live portal, run `uv run python -m tests.fixtures.record_e_nabavki`. The recorder masks every personal field and refuses to write a file in which a personal value survived. Then update the tests' expected values.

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
