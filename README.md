# FAIR Studio

FAIR cyber risk quantification: multi-organisation, multi-user, wizard-led, with an AI agent harness whose suggestions always
show their basis.

## What is built
| Part | Where | State |
|---|---|---|
| FAIR Monte Carlo engine (triangular default; uniform and PERT available; controls, what-ifs, sensitivity) | `src/fairstudio/engine.py` | Done, tested against your workbook |
| Agent harness: skills, tools, approval gate, basis rule, roles, audit; automatic research with citations | `src/fairstudio/agent/`, `research.py`, `skills/` | Done, tested; settings for model and search exist, no model client yet |
| **Sign-in, organisations, roles, sessions** | `auth.py`, `routes.py`, `admin.py` | **Done (this stage), tested on real Postgres** |
| Database: Postgres 16, migrations, row-level security, restricted app role, append-only audit log | `db/migrations/`, `migrate.py` | Done, tested |
| HTTP API: health, sign-in, members, skills, simulate | `api.py` | Done |
| **Saved scenarios (versioned), organisation-wide control library, saved runs, settings, portfolio dashboard** | `store.py`, `routes_data.py`, `db/migrations/003_scenarios.sql` | **Done (this stage), tested on real Postgres** |
| Web app: sign-in, organisation switcher, dashboard, scenario list and editor, control library, settings, People | `web/` | Done: 42 tests, type-checked, production build |
| Docker: db, migrate, api, web (+ test) | `docker-compose.yml`, `Dockerfile`, `web/Dockerfile` | Written; **not built where this was developed** (see limits) |
| Risk register and approvals, evidence, reports, Excel import, AI research | | Not yet |

## Run with Docker
    cp .env.example .env          # replace the two passwords (openssl rand -hex 24); leave the rest
    docker compose up --build     # database, migrations, API, web app

Create the first organisation and its admin (asks for a password, 12+ characters):

    docker compose run --rm api python -m fairstudio.admin create-org-admin --org "My Organisation" --email you@example.com --name "Your Name"

Then open **http://127.0.0.1:3000** and sign in. API docs for developers: http://127.0.0.1:8000/docs.

### Manage organisations (platform owner)
A platform owner creates and deletes organisations on a separate page at **http://127.0.0.1:3000/admin**.
This page sits outside every organisation and has its own sign-in. Organisation admins cannot create organisations.
Make the first platform owner with the server command (asks for a password, 12+ characters):

    docker compose run --rm api python -m fairstudio.admin create-platform-owner --email you@example.com --name "Your Name"

On the /admin page the platform owner can create an organisation with its first admin, see all organisations,
and delete an organisation. Delete asks you to type the organisation name, then removes the organisation and all its data.

### Demo data (optional)
Fill a demo organisation with 4 scenarios, 20 controls, 5 assets and an appetite of ₦50M:

    docker compose run --rm api python -m fairstudio.seed --password-env DEMO_PASSWORD

Set `DEMO_PASSWORD` first, or leave the flag out and the command asks for a password. Sign in as `demo@fairstudio.local`.
The command is safe to repeat; it skips what is already there.
Run all tests (including the database ones): `docker compose --profile test run --rm test`.

**Upgrading from an earlier version:** just `docker compose up --build`. The `migrate` service adds what is new and keeps your data. (From the very first version with the shared access key, it also adds the sign-in tables; create your admin afterwards.) The `migrate` service recognises your
existing database, keeps your data and adds the sign-in tables. `API_KEY` in your old `.env` is no longer used. Then create your
admin with the command above.

### If something does not start
    docker compose ps                  # which container is unhealthy or exited
    docker compose logs migrate        # database setup (look at the last lines)
    docker compose logs api            # the API
The migrate step now prints a plain explanation for the common problems. The usual one: **"The database refused the password"**.
A database keeps the passwords it was first created with, so changing `DB_OWNER_PASSWORD` or `APP_DB_PASSWORD` in `.env` afterwards
does not change them. Put the original passwords back, or (if nothing is worth keeping) `docker compose down -v` to delete the
database and start fresh.

### How saving works (stage 1)
- **Scenarios** are saved per organisation with a code (SCN-01, SCN-02, ...). Every real change makes a new **version**; renaming alone does
  not. Older versions are kept. If two people edit at once, the second save is refused with a clear message instead of overwriting.
  Scenarios are archived, never deleted, so the audit trail stays complete.
- **Control library.** A control's **status** (implemented, partly implemented, not implemented) belongs to the organisation, so it is the
  same in every scenario: change it once and every scenario follows the next time it is run. A control's **effect** can differ by scenario
  (MFA cuts phishing success by 70% but not ransomware): each scenario uses the library's default effect unless you type its own.
- **Runs** are saved with the exact inputs, the effective control effects, the seed and the engine version. Replaying a saved run through
  `/simulate` gives identical numbers. Changing the library later never alters an old result.
- **Dashboard** adds the organisation's scenarios correctly: expected losses add, but the 1-in-10 and 1-in-20 figures are taken from the
  combined simulation (each scenario has its own independent random stream), not by adding each scenario's percentile. It is calculated
  live from the saved scenarios, so it can differ from a single scenario's own run by normal sampling noise (about 1%).
- **Settings** (admins): risk appetite (default 50M), risk levels (defaults from your workbook: Medium above 50M, High above 200M,
  Critical above 400M, judged on the average yearly loss), simulation defaults, the share counted for a partly implemented control (50%),
  and whether draft scenarios count in dashboard totals. **Until the approval stage exists, drafts are counted**; the setting is there
  to switch that off later.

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
- A platform owner creates and deletes organisations on the separate **/admin** page, or with `create-org-admin` on the command line. Delete leaves the append-only audit rows of the deleted organisation in place. There is no screen for the audit log yet.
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
                                                    # (or TEST_DB_OWNER_PASSWORD / TEST_DB_APP_PASSWORD, as docker compose sets them)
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

## Choosing the model and the web search
An admin chooses both on the **AI settings** page in the web app (sign in, then pick it in the menu). The page shows what is
set, which setting is still missing, and it never shows a key again. Values saved there are kept in `ai_settings.json` and they
take precedence over `.env`; the container keeps that file in the `ai_settings` volume. You can also use `.env` instead:

    AI_MODEL_PROVIDER=openai        # or ollama, azure-openai ... leave empty to keep AI off
    AI_MODEL_NAME=gpt-4.1-mini      # the exact model name of your provider
    AI_MODEL_BASE_URL=              # only if your provider needs one
    AI_MODEL_API_KEY=               # not needed for a local ollama
    SEARCH_PROVIDER=tavily          # tavily is the supported web search; none turns research off
    TAVILY_API_KEY=tvly-...

To see the same status as data, sign in and open **http://127.0.0.1:8000/ai/status**. It never shows a key. While
`AI_MODEL_PROVIDER` is empty the AI pages stay empty and nothing is sent to any provider. A client for the model is not written
yet; the search provider is (`providers.py`).

## Automatic research
The model finds and reads sources and extracts figures; `research.derive_three_point` does the arithmetic (min/max from reported
lows/highs, likely = weighted median by reliability x location x recency; confidence from number and locality of publishers). The
harness rejects any suggestion whose public/regulator/standard source lacks a link and read date, marks fetched pages as untrusted,
and queues evidence additions and value changes for human approval.

## Roadmap
1. ~~Foundation~~ 2. ~~Sign-in, organisations, roles~~ 3. ~~Saving scenarios, control library, dashboard~~ 4. Excel import (your workbook
into the library and scenarios), then risk register and reviewer approval 5. Attach a model and a web search provider; evidence library; AI suggestions
6. Reports, notifications, audit screen, forgot-password and email invitations, phone and tablet layouts.
