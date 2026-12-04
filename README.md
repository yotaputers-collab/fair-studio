# FAIR Studio

FAIR cyber risk quantification: multi-organisation, multi-user, wizard-led, with an AI agent harness whose
suggestions always show their basis. This is the **foundation (phase 1)**; the UI follows the approved mockup.

## What is built
| Part | Where | State |
|---|---|---|
| FAIR Monte Carlo engine (triangular default; uniform / PERT available; controls, what-ifs, sensitivity) | `src/fairstudio/engine.py` | Done, tested |
| Reproduces your workbook's formulas and summary figures | `tests/test_engine.py` | Done |
| Agent harness: skills, tools, approval gate, basis rule, roles, audit | `src/fairstudio/agent/` | Done, tested; no model attached |
| Research: derive a range from cited data points | `src/fairstudio/research.py` | Done, tested; no search provider attached |
| Skills as `SKILL.md` folders | `skills/` | 3 starter skills |
| Multi-tenant database (Postgres 16, row-level security, restricted app role, append-only audit log) | `db/schema.sql`, `db/init/02_roles.sh` | Run and tested on real Postgres (5 isolation tests) |
| HTTP API: `/health`, `/health/db`, `/skills`, `/simulate` (API-key protected) | `src/fairstudio/api.py` | Done, tested |
| Web app, slice 1: scenario wizard (Scenario, Estimate, Controls) and plain-language results with chart, on the real `/simulate` | `web/` | Done: 17 tests, type-checked, production build |
| Docker: images and compose stack (web + api + Postgres), test image | `Dockerfile`, `docker-compose.yml` | Written; **not built here** (see below) |
| CLI to run a scenario from JSON | `python -m fairstudio.cli examples/scn_01.json` | Done |

## Run with Docker
    cp .env.example .env          # then replace every value with your own secrets
    docker compose up --build     # Postgres 16, API and web app
    # user interface:  http://127.0.0.1:3000      API docs:  http://127.0.0.1:8000/docs
    curl http://127.0.0.1:8000/health
    curl -X POST http://127.0.0.1:8000/simulate -H "X-API-Key: <API_KEY from .env>" -H "Content-Type: application/json" \
         -d "{\"scenario\": $(cat examples/scn_01.json), \"n\": 10000, \"seed\": 1, \"appetite\": 50000000}"
    docker compose --profile test run --rm test      # all tests, including the database isolation tests
What the setup does: the database starts empty and runs `schema.sql`, then creates a restricted role (`fairstudio_app`) that cannot
bypass row-level security or edit the audit log. The API connects as that role. The database port is not published. The API listens
on 127.0.0.1 only, runs as a non-root user with a read-only filesystem and no extra capabilities.

**The web app (slice 1)** lets you build a scenario (or load SCN-01 from your workbook), enter minimum / most likely / maximum
values with plain-language checks, list controls, run the simulation and read the result: averages, bad-year figures, a chart,
what drives the result, and a CSV download. Nothing is saved yet, and there is no login or AI. The web server forwards only
`/api/simulate` and `/api/health`, and adds the access key itself, so the key never reaches the browser. For that reason anyone who
can open port 3000 can run simulations: keep it local until login is built.

**Honest limits**
- The web app is tested with component tests (no real browser) and its web server config with a real nginx. Its Docker image is not built here.
- I could not run Docker where this was built. The Dockerfile and compose file are untested as images. I did test every step they
  perform: a clean install, the API as an unprivileged user, the init scripts against real Postgres 16, and all 47 tests.
  Expect to run `docker compose up --build` once and report any error.
- Database init scripts run only on the first start of an empty volume. Changing a password in `.env` later needs
  `ALTER ROLE` or `docker compose down -v` (which deletes the data).
- Authentication is one shared API key. There is no user login, TLS or per-organisation access yet. Do not expose the port.
- `API_KEY` may contain any visible characters except double quotes, backslashes and dollar signs (and no spaces or line breaks).
  A hex key from `openssl rand -hex 32` is the safest choice.
- Python dependencies are pinned in `constraints.txt` (used by both Docker images). A build once failed because an unpinned library
  released a breaking update (opentelemetry-api 1.46 with FastAPI 0.165). To update, change versions in a clean environment,
  run the tests, then regenerate the file with `pip freeze`. The web app is pinned by `web/package-lock.json`.
- No backups are configured for the `pgdata` volume.

## Run without Docker
    pip install -e ".[dev]"
    pytest
    python -m fairstudio.cli examples/scn_01.json --seed 1   # triangular by default

## Decisions recorded (from your answers)
- Default distribution is **triangular** (your intent). The workbook actually samples uniformly and ignores "Most Likely"; the engine can still reproduce the workbook with `--dist uniform`.
- **CTRL-007 is implemented.** Control status is organisation-wide, so it applies to every scenario (the workbook had it Not Implemented in the library and in SCN_02).
- **CTRL-011 in SCN_04 is Full-disk encryption**, not the Incident Response Plan. It needs its own library entry and researched effectiveness values (the sheet copied the Incident Response Plan's).
- Justifications were best effort. The agent researches and proposes inputs with citations (`research.py`, `skills/evidence_research`).

## Verification against the V2 workbook (full detail in Workbook_Verification_Report.md)
The per-iteration formulas, control combining (Partial = 0.5) and summary statistics reproduce for all four scenarios (tests).
Errors found in the workbook, not the engine: "Without Controls" is one random iteration, not an average; dashboard P90/P95 add
scenario percentiles; SCN_04 proposed-control formulas skip and double-count controls; control names/IDs disagree between
SCN_04 and the library; SCN_02/SCN_03 justification ranges differ from simulated inputs; SCN_01 runs 1,001 iterations; unseeded RAND().

## Automatic research (new)
The model finds and reads sources and extracts figures; `research.derive_three_point` does the arithmetic (min/max from reported
lows/highs, likely = weighted median by reliability x location x recency; confidence from number and locality of publishers).
The harness rejects any suggestion whose public/regulator/standard source lacks a link and the date it was read, marks fetched
pages as untrusted, and queues evidence additions and value changes for human approval. No search provider is attached yet
(`SearchProvider` interface).

## Design rules enforced by the harness (not by the model)
- A tool runs only if a skill enabled for the user's organisation lists it.
- AI writes never run directly: they become pending changes a person approves.
- Every suggestion must have a basis (source type + reference) or it is rejected.
- Viewers and reviewers cannot make or approve AI changes. Other organisations cannot see your changes.
- Calculations are done by the engine, never by the model. Every action is audit-logged.

## Roadmap
1. **Foundation (this)**: engine, harness, schema.
2. Real authentication, organisations/users/roles on the API (the schema and Docker stack exist); Excel import (Control_Library, SCN sheets).
3. Web app: slice 1 done (wizard + results). Next: saving, dashboard, risk register + reviewer approval, control library + what-if.
4. Attach a model provider behind `LLMClient`; context/asset insights; evidence library; AI suggestions with basis.
5. Reports (PDF/Word/PowerPoint), notifications, audit views, tablet/phone layouts.

## Decisions needed
Stack confirmation (proposed: Python + FastAPI + PostgreSQL + React) · hosting and data residency ·
which model provider(s) · who may create custom skills · whether rejected scenarios archive or return to draft.
