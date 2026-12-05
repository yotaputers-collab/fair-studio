# FAIR Studio

FAIR cyber risk quantification: multi-organisation, multi-user, wizard-led, with an AI agent harness whose suggestions always
show their basis.

## What is built
| Part | Where | State |
|---|---|---|
| FAIR Monte Carlo engine (triangular default; uniform and PERT available; controls, what-ifs, sensitivity) | `src/fairstudio/engine.py` | Done, tested against your workbook |
| Agent harness: skills, tools, approval gate, basis rule, roles, audit; automatic research with citations | `src/fairstudio/agent/`, `research.py`, `skills/` | Done, tested; no model or search provider attached yet |
| **Sign-in, organisations, roles, sessions** | `auth.py`, `routes.py`, `admin.py` | **Done (this stage), tested on real Postgres** |
| Database: Postgres 16, migrations, row-level security, restricted app role, append-only audit log | `db/migrations/`, `migrate.py` | Done, tested |
| HTTP API: health, sign-in, members, skills, simulate | `api.py` | Done |
| Web app: sign-in, organisation switcher, People page (admins), scenario wizard and results | `web/` | Done |
| Docker: db, migrate, api, web (+ test) | `docker-compose.yml`, `Dockerfile`, `web/Dockerfile` | Written; **not built where this was developed** (see limits) |
| Saving scenarios, risk register, approvals, evidence, reports, Excel import | | Not yet |

## Run with Docker
    cp .env.example .env          # replace the two passwords (openssl rand -hex 24); leave the rest
    docker compose up --build     # database, migrations, API, web app

Create the first organisation and its admin (asks for a password, 12+ characters):

    docker compose run --rm api python -m fairstudio.admin create-org-admin --org "My Organisation" --email you@example.com --name "Your Name"

Then open **http://127.0.0.1:3000** and sign in. API docs for developers: http://127.0.0.1:8000/docs.
Run all tests (including the database ones): `docker compose --profile test run --rm test`.

**Upgrading from the earlier version (shared access key):** just `docker compose up --build`. The `migrate` service recognises your
existing database, keeps your data and adds the sign-in tables. `API_KEY` in your old `.env` is no longer used. Then create your
admin with the command above.

### How people and access work
- Each organisation has its own people and data. A person can belong to several organisations with a different role in each, and
  switches between them in the sidebar. Database row-level security keeps organisations apart even if application code has a bug.
- Roles: **Admin** (manages people, runs simulations), **Analyst** (builds scenarios, runs simulations), **Reviewer** (will approve
  scenarios; cannot simulate), **Viewer** (read only). An organisation always keeps at least one active admin.
- Admins add people with a temporary password; the person must choose their own at first sign-in. Admins can switch people off
  (they are signed out at once) and reset passwords.
- Sessions are a random token in an HttpOnly cookie (12 hours; only a hash is stored). Passwords use Argon2. Five wrong attempts
  lock that email and address for 15 minutes. State-changing requests must carry `X-Requested-With: fairstudio`, which another website
  cannot add. Every change to people is recorded in the audit log; sign-ins are recorded separately.

### Honest limits
- I could not run Docker where this was developed. Every step the containers perform was tested another way: clean installs from the
  pinned versions, the migration runner and first-admin command against real Postgres 16, the API behind a real nginx using the
  exact config, and all tests. Expect to run `docker compose up --build` once and report any error.
- No self-service "forgot password", email invitations, two-factor sign-in or single sign-on yet. An admin resets passwords.
- Organisations are created from the command line only. There is no screen for the audit log yet.
- The lockout counter is in memory: it resets when the API restarts and is per API process.
- Over plain http (local use) the cookie cannot be marked Secure. Put a TLS reverse proxy in front for anything beyond your own
  machine and set `COOKIE_SECURE=true`. Ports are bound to 127.0.0.1 only.
- Database passwords in `.env` should be letters and digits (no spaces, quotes or `$`). No backups are configured for `pgdata`.
- Python dependencies are pinned in `constraints.txt` (a build once failed when an unpinned library released a breaking update).
  To update: change versions in a clean environment, run the tests, regenerate with `pip freeze`. The web app is pinned by
  `web/package-lock.json`.
- Database changes go in new files in `db/migrations/` (never edit an applied one). Migrations run on every start.

## Run without Docker
    pip install -e ".[dev]"
    pytest                                          # database tests are skipped unless TEST_DB_OWNER_URL / TEST_DB_APP_URL are set
    python -m fairstudio.cli examples/scn_01.json --seed 1
    cd web && npm install && npm test && npm run dev    # needs the API on port 8000

## Decisions recorded
- Default distribution is **triangular** (your intent). The workbook actually samples uniformly and ignores "Most Likely"; the engine
  reproduces it with `--dist uniform`.
- **CTRL-007 is implemented**, and a control's status is organisation-wide.
- **CTRL-011 in SCN_04 is Full-disk encryption**, not the Incident Response Plan; it needs its own library entry and researched values.
- Justifications are best effort: the agent researches and proposes inputs with citations.

## Workbook verification (details in Workbook_Verification_Report.md)
Formulas, control combining (Partial = 0.5) and summary statistics reproduce for all four scenarios. Errors found in the workbook: the
"Without Controls" cell is a single random iteration; dashboard P90/P95 add scenario percentiles; SCN_04 proposed-control formulas skip
and double-count controls; control names differ between SCN_04 and the library; SCN_02/03 justification ranges differ from simulated
inputs; SCN_01 runs 1,001 iterations; results use unseeded RAND().

## Automatic research
The model finds and reads sources and extracts figures; `research.derive_three_point` does the arithmetic (min/max from reported
lows/highs, likely = weighted median by reliability x location x recency; confidence from number and locality of publishers). The
harness rejects any suggestion whose public/regulator/standard source lacks a link and read date, marks fetched pages as untrusted,
and queues evidence additions and value changes for human approval.

## Roadmap
1. ~~Foundation~~ 2. ~~Sign-in, organisations, roles~~ 3. **Saving scenarios** (stored per organisation), dashboard, risk register and
reviewer approval, control library 4. Excel import 5. Attach a model and a web search provider; evidence library; AI suggestions
6. Reports, notifications, audit screen, forgot-password and email invitations, phone and tablet layouts.
