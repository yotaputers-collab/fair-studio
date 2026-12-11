"""HTTP API: health checks, sign-in, organisations and members, skill list and the simulation engine.
Access is by session cookie (see auth.py). State-changing requests must carry the header X-Requested-With: fairstudio,
which a web page on another site cannot add (cross-site request protection)."""
from __future__ import annotations

import os
import re
import time
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .agent.builtin import default_registry, research_registry
from .agent.harness import Actor, Harness
from .agent.skills import load_skills
from .agent.tools import Tool
from . import nist, providers, simcore, store
from . import workbook as workbook_reader
from .auth import Ctx, get_ctx, require_admin, require_analyst
from .routes import auth_router, orgs_router
from .routes_data import (assets_router, context_router, controls_router, dashboard_router, evidence_router,
                          scenarios_router, settings_router)
from .engine import ENGINE_VERSION

app = FastAPI(title="FAIR Studio API", version=ENGINE_VERSION)

Triple = list[float]


@app.middleware("http")
async def require_csrf_header(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "fairstudio":
        return JSONResponse({"detail": "missing X-Requested-With header"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"  # responses are personal: never keep them in a cache
    return response


app.include_router(auth_router)
app.include_router(orgs_router)
app.include_router(settings_router)
app.include_router(context_router)
app.include_router(assets_router)
app.include_router(controls_router)
app.include_router(scenarios_router)
app.include_router(evidence_router)
app.include_router(dashboard_router)


class ControlIn(BaseModel):
    id: str = Field(max_length=40)
    name: str = Field(max_length=200)
    tef_red: float = Field(0, ge=0, le=1)
    vuln_red: float = Field(0, ge=0, le=1)
    lm_red: float = Field(0, ge=0, le=1)
    implemented: bool = False
    coverage: float = Field(1, ge=0, le=1)


class ScenarioIn(BaseModel):
    id: str = Field(max_length=40)
    name: str = Field(max_length=200)
    tef: Triple = Field(min_length=3, max_length=3)
    vuln: Triple = Field(min_length=3, max_length=3)
    primary: Triple = Field(min_length=3, max_length=3)
    secondary: Triple = Field(min_length=3, max_length=3)
    controls: list[ControlIn] = Field(default_factory=list, max_length=50)


class SimulateIn(BaseModel):
    scenario: ScenarioIn
    n: int = Field(10_000, ge=100, le=200_000)
    seed: int | None = Field(None, ge=0, lt=2**31)
    dist: Literal["uniform", "triangular", "pert"] = "triangular"
    appetite: float | None = Field(None, ge=0)
    cases: list[Literal["inherent", "current", "proposed"]] = ["inherent", "current", "proposed"]


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "engine_version": ENGINE_VERSION}


@app.get("/health/db")
def health_db() -> dict:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise HTTPException(503, "database is not configured")
    try:
        import psycopg
        with psycopg.connect(url, connect_timeout=3) as c:
            c.execute("SELECT 1")
    except Exception:  # never echo connection details
        raise HTTPException(503, "database is not reachable")
    return {"status": "ok"}


@app.get("/ai/status")
def ai_status(ctx: Ctx = Depends(get_ctx)) -> dict:
    """Which model and search provider are set. No secret is returned."""
    return providers.ai_status()


class AiSettingsIn(BaseModel):
    """One save from the AI settings page. A key left out (null) keeps its saved value; "" removes it."""
    model_provider: str = Field("", max_length=40)
    model_name: str = Field("", max_length=120)
    model_base_url: str = Field("", max_length=300)
    model_api_key: str | None = Field(None, max_length=500)
    search_provider: str = Field("", max_length=40)
    tavily_api_key: str | None = Field(None, max_length=500)


@app.get("/ai/settings")
def get_ai_settings(ctx: Ctx = Depends(require_admin)) -> dict:
    return providers.ai_status()


@app.put("/ai/settings")
def put_ai_settings(body: AiSettingsIn, ctx: Ctx = Depends(require_admin)) -> dict:
    """Save the AI settings from the web page. Only an admin can do this. No secret is echoed back."""
    provider = body.model_provider.strip().lower()
    if provider and provider not in providers.MODEL_PROVIDERS:
        raise HTTPException(422, "Unknown model provider: use " + ", ".join(providers.MODEL_PROVIDERS))
    search = body.search_provider.strip().lower() or "tavily"
    if search not in providers.SEARCH_PROVIDERS:
        raise HTTPException(422, "Unknown search provider: use tavily or none")
    for label, value in (("The model name", body.model_name), ("The base URL", body.model_base_url)):
        if re.search(r"\s", value.strip()):
            raise HTTPException(422, f"{label} must not contain spaces")
    updates = {"AI_MODEL_PROVIDER": provider, "AI_MODEL_NAME": body.model_name.strip(),
               "AI_MODEL_BASE_URL": body.model_base_url.strip(), "SEARCH_PROVIDER": search}
    if body.model_api_key is not None:
        updates["AI_MODEL_API_KEY"] = body.model_api_key
    if body.tavily_api_key is not None:
        updates["TAVILY_API_KEY"] = body.tavily_api_key
    for name in providers.SECRET_NAMES:
        if name in updates and ("\n" in updates[name] or "\r" in updates[name]):
            raise HTTPException(422, "A key must be one line")
    try:
        providers.save_settings({k: v.strip() for k, v in updates.items()})
    except OSError:
        raise HTTPException(500, "cannot write the settings file; ask the administrator to check the folder permissions")
    return providers.ai_status()


class SuggestIn(BaseModel):
    scenario_id: str = Field(min_length=1, max_length=64)
    # inputs: the four risk ranges. controls: which NIST controls to add. control_effect: the effect of one control.
    focus: Literal["inputs", "controls", "control_effect"] = "inputs"
    control_id: str | None = Field(default=None, max_length=64)


# A suggestion run must end well before the 120 s web proxy timeout, so the page gets a real error, not a cut-off.
SUGGEST_BUDGET_SECONDS = 90
SUGGEST_CALL_SECONDS = 40
SUGGEST_MAX_STEPS = 3


def _scenario_prompt(d: dict, basis: dict | None = None) -> str:
    """The message the agent reads: the scenario as it is now, the organisation it belongs to, and what to do."""
    def triple(key: str) -> str:
        v = d.get(key)
        return " / ".join(f"{x:g}" for x in v) if isinstance(v, list) and len(v) == 3 else "not set"

    basis = basis or {}
    org = basis.get("context") or {}
    assets = basis.get("assets") or []

    def fact(key: str) -> str:
        return str(org.get(key) or "not recorded")

    asset_lines = [f"  - {a.get('name', '')} (criticality: {a.get('criticality') or 'not set'}; "
                   f"data held: {a.get('data_held') or 'not set'}; exposure: {a.get('exposure') or 'not set'}"
                   + (f"; notes: {a['notes']}" if a.get("notes") else "") + ")" for a in assets]
    controls = d.get("controls") or []
    lines = [f"Scenario {d.get('code', '')}: {d.get('name', '')}".strip(),
             f"Description: {d.get('description') or 'none'}".strip(),
             "",
             "Organisation context:",
             f"  sector: {fact('sector')}",
             f"  size: {fact('size_band')}",
             f"  countries: {fact('countries')}",
             f"  rules and regulators that apply: {fact('regulations')}",
             f"  what it cannot afford to lose: {fact('crown_jewels')}",
             f"  other background: {fact('notes')}",
             "Assets it depends on:",
             *(asset_lines or ["  (none recorded yet)"]),
             "",
             "Current inputs as min / likely / max:",
             f"  event frequency (tef): {triple('tef')}",
             f"  vulnerability (vuln): {triple('vuln')}",
             f"  primary loss: {triple('primary')}",
             f"  secondary loss: {triple('secondary')}",
             "Controls: " + (", ".join(f"{c.get('code', '')} {c.get('name', '')}" for c in controls) or "none"),
             "",
             "Task: suggest better ranges for these four inputs. Judge each one against the organisation context and the "
             "assets above, not from a generic example: a critical, internet-facing asset that holds regulated data carries "
             "more risk than an internal one. Give a basis for each one, or say what data is missing. Use tools to look for "
             "evidence before you suggest a value. If the context or the asset list is thin, say which facts to add first and "
             "set confidence to low. Finish with a say action that explains your answer in plain words.",
             "",
             "Two tools make a formal proposal. A person must approve each one, so you never change data yourself.",
             "fair.propose_value args: {\"scenario_id\": \"" + str(d.get("id", "")) + "\", "
             "\"factor\": \"tef|vuln|primary|secondary\", \"value\": [min, likely, max], "
             "\"confidence\": \"high|medium|low\", \"reason\": \"<one line>\"}",
             "evidence.propose_add args: {\"title\": \"<title>\", \"url\": \"https://...\", \"publisher\": \"<publisher>\", "
             "\"year\": 2025, \"source_type\": \"public_report|regulator|standard|your_data|expert_estimate\", "
             "\"reliability\": \"high|medium|low\", \"reason\": \"<one line>\"}"]
    return "\n".join(lines)


INPUT_FACTORS = ("tef", "vuln", "primary", "secondary")
INPUT_METHOD = "The AI compared your range with your organisation context, the assets you listed and this scenario. Check the sources before you accept."


def _factor_in(target: object) -> str | None:
    """Read the factor from a suggestion target such as "SCN-01.vuln" or "vuln"."""
    words = re.split(r"[^a-z0-9]+", str(target).lower())
    for key in INPUT_FACTORS:
        if key in words:
            return key
    return None


def _triple(value: object) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    try:
        return [float(x) for x in value]  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _confidence(value: object) -> str:
    c = str(value or "").strip().lower()
    return c if c in ("high", "medium", "low") else "low"


def _control_effect_item(control: dict, proposals: list[dict]) -> dict | None:
    """Turn the agent's control-effect proposal into one stored suggestion row. The AI gives no range here, so the
    confidence is low and the gap says that no source was given."""
    for ch in proposals:
        args = ch.get("args") if isinstance(ch.get("args"), dict) else {}
        if ch.get("tool") != "control.propose_change" or str(args.get("control_id", "")) != str(control.get("id", "")):
            continue
        try:
            tef, vuln, lm = (float(args[k]) for k in ("tef_red", "vuln_red", "lm_red"))
        except (KeyError, TypeError, ValueError):
            continue
        if not all(0 <= v <= 1 for v in (tef, vuln, lm)):
            continue
        reason = str(args.get("reason", "")).strip()
        return {"control_id": str(control["id"]), "tef": tef, "vuln": vuln, "lm": lm, "confidence": "low", "sources": [],
                "gap": "The AI gave no source and no confidence for this effect.",
                "method": (reason + " " if reason else "")
                          + "The AI judged this effect from your organisation context and the assets you listed."}
    return None


def _input_suggestion_rows(d: dict, out: object, proposals: list[dict]) -> list[dict]:
    """One row per factor: the range, its confidence, its sources, its gap and its method.
    Values the model proposed through a write tool are included when no suggestion carried the same factor."""
    rows: dict[str, dict] = {}
    for s in getattr(out, "suggestions", []):
        factor = _factor_in(getattr(s, "target", ""))
        value = _triple(getattr(s, "value", None))
        if not factor or value is None or factor in rows:
            continue
        rows[factor] = {"factor": factor, "min": value[0], "likely": value[1], "max": value[2],
                        "confidence": _confidence(getattr(s, "confidence", "low")),
                        "sources": [{"source_type": b.source_type, "reference": b.reference, "note": b.note,
                                     "url": b.url, "retrieved_at": b.retrieved_at} for b in getattr(s, "basis", [])],
                        "gap": "; ".join(getattr(s, "gaps", []) or []) or "none found", "method": INPUT_METHOD,
                        "change_id": None}
    for ch in proposals:
        args = ch.get("args") if isinstance(ch.get("args"), dict) else {}
        if ch.get("tool") != "fair.propose_value":
            continue
        factor = str(args.get("factor", "")).strip().lower()
        value = _triple(args.get("value"))
        if factor not in INPUT_FACTORS or value is None or factor in rows:
            continue
        rows[factor] = {"factor": factor, "min": value[0], "likely": value[1], "max": value[2],
                        "confidence": _confidence(args.get("confidence")),
                        "sources": [], "gap": "The AI gave no basis for this value.",
                        "method": "The AI proposed this value directly. Approve it only if you agree with it.",
                        "change_id": ch.get("id")}
    return [rows[k] for k in INPUT_FACTORS if k in rows]


def _pct(value: object) -> str:
    try:
        return f"{float(value):.0%}"  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "not set"


def _org_block(basis: dict) -> list[str]:
    """The organisation facts the model must judge against. Shared by every suggestion prompt."""
    org = basis.get("context") or {}
    assets = basis.get("assets") or []

    def fact(key: str) -> str:
        return str(org.get(key) or "not recorded")

    asset_lines = [f"  - {a.get('name', '')} (criticality: {a.get('criticality') or 'not set'}; "
                   f"data held: {a.get('data_held') or 'not set'}; exposure: {a.get('exposure') or 'not set'}"
                   + (f"; notes: {a['notes']}" if a.get("notes") else "") + ")" for a in assets]
    return ["Organisation context:",
            f"  sector: {fact('sector')}",
            f"  size: {fact('size_band')}",
            f"  countries: {fact('countries')}",
            f"  rules and regulators that apply: {fact('regulations')}",
            f"  what it cannot afford to lose: {fact('crown_jewels')}",
            f"  other background: {fact('notes')}",
            "Assets it depends on:",
            *(asset_lines or ["  (none recorded yet)"])]


def _controls_prompt(d: dict, basis: dict) -> str:
    """Ask for NIST controls worth adding, with an effect for this organisation and this scenario."""
    existing = d.get("controls") or []
    have = ", ".join(f"{c.get('code', '')} {c.get('name', '')}".strip() for c in existing) or "none"
    short = nist.pick(f"{d.get('name', '')} {d.get('description', '')} {d.get('name', '')}", 8)
    rows = [f"  - {c['id']} {c['name']} ({c['family']}): starting effect fewer attempts {_pct(c['tef_red'])}, "
            f"fewer successes {_pct(c['vuln_red'])}, smaller loss {_pct(c['lm_red'])}. {c['why']}" for c in short]
    return "\n".join([
        f"Scenario {d.get('code', '')}: {d.get('name', '')}".strip(),
        f"Description: {d.get('description') or 'none'}".strip(),
        "",
        *_org_block(basis),
        "",
        f"Controls already in the library: {have}",
        "",
        "NIST SP 800-53 Rev 5 controls that often fit this kind of scenario (effect is the share of risk removed):",
        *rows,
        "",
        "Task: choose at most three controls from this list that this organisation most needs for this scenario, and "
        "that it does not already have. Set the effect from the organisation context and the assets above, not from "
        "the starting effect alone: give a larger effect only when the context supports it. Give one short reason for "
        "each one. If the context or the asset list is thin, say which facts to add first and set confidence to low. "
        "A person approves each proposal, so you never change data yourself. Finish with a say action that explains "
        "your answer in plain words.",
        "",
        "control.propose_add args: {\"code\": \"IA-2\", \"name\": \"<control name>\", \"description\": "
        "\"<one line>\", \"tef_red\": 0.0, \"vuln_red\": 0.4, \"lm_red\": 0.1, \"reason\": \"<one line>\"}. "
        "The three values are shares between 0 and 1.",
    ])


def _agent_prompt(basis: dict, register: list[dict], controls: list[dict], d: dict | None, question: str) -> str:
    """A free question from the agent workspace, with the organisation's own facts attached."""
    names = [f"  - {r['code']}: {r['name']}" for r in register] or ["  (none yet)"]
    have = ", ".join(f"{c['code']} {c['name']} ({c['status']})" for c in controls) or "none"
    lines = ["You are the FAIR Studio assistant for this organisation. Answer in plain words, with short sentences.",
             "", *_org_block(basis), "", "Scenarios in the register:", *names, "", f"Controls in the library: {have}", ""]
    if d:
        lines += [f"The question is about scenario {d['code']}: {d['name']}",
                  f"Inputs min / likely / max: tef {d['tef']}, vuln {d['vuln']}, primary {d['primary']}, secondary {d['secondary']}",
                  "Linked controls: " + (", ".join(f"{c['code']} {c['name']}" for c in d["controls"]) or "none"), ""]
    lines += [f"Question: {question}", "",
              "Use these tools when they help: fair.simulate (run numbers), control.lookup (find a control in the library), "
              "asset.insights (read the context and assets), research.search and research.fetch (find public sources).",
              "Every value you suggest must carry a basis: source type and reference. Say what data is still missing.",
              "Never change data yourself. Use control.propose_add, control.propose_change, fair.propose_value or "
              "risk.propose_candidate, which a person approves. Do not show raw tool output.",
              "Finish with a say action that answers the question in plain words."]
    return "\n".join(lines)


def _agent_trace(events: list[dict]) -> list[dict]:
    """A short run trace for the page. Only the fields the page shows, never the whole audit record."""
    keep = {"run_started", "tool_run", "change_proposed", "suggestion", "suggestion_rejected", "tool_denied", "run_finished"}
    return [{"type": e["type"], "tool": str(e.get("tool") or ""), "target": str(e.get("target") or ""),
             "reason": str(e.get("reason") or ""), "ts": str(e.get("ts") or "")}
            for e in events if e.get("type") in keep]


def _risks_prompt(basis: dict, register: list[dict], controls: list[dict]) -> str:
    """Ask which risks this organisation should assess, with the reasons and the gaps."""
    assets = basis.get("assets") or []
    names = [f"  - {r['code']}: {r['name']}" for r in register] or ["  (none yet)"]
    have = ", ".join(f"{c['code']} {c['name']}" for c in controls) or "none"
    short = nist.pick(" ".join(str(a.get("name", "")) for a in assets) + " " +
                      str((basis.get("context") or {}).get("sector", "")), 6)
    rows = [f"  - {c['id']} {c['name']} ({c['family']}): {c['why']}" for c in short]
    return "\n".join([
        "Task: propose up to five cyber risks this organisation should assess. Use the facts below, not a generic list.",
        "",
        *_org_block(basis),
        "",
        "Scenarios already in the risk register:",
        *names,
        "",
        f"Controls already in the library: {have}",
        "",
        "NIST SP 800-53 Rev 5 controls that often fit these assets:",
        *rows,
        "",
        "For each risk give: a short name; one line of description; the asset it hits; the threat actor in plain words; "
        "relevance high, medium or low; the control gap today; the regulator or rule that makes it matter; whether it "
        "repeats a register scenario above (name it); what you filled in; and what data is still missing. Also give "
        "four starting ranges as min / likely / max: tef (times a year), vuln (share from 0 to 1), primary and secondary "
        "loss (naira a year). Say which ranges you filled and which are rough. If the context or asset list is thin, say "
        "which facts to add first and use low relevance.",
        "",
        "Call this tool once per risk. A person drafts or dismisses each one, so you never create a scenario yourself.",
        "risk.propose_candidate args: {\"name\": \"<short name>\", \"description\": \"<one line>\", \"asset\": \"<asset name>\", "
        "\"actor\": \"<threat actor>\", \"relevance\": \"high|medium|low\", \"control_gap\": \"<one line>\", "
        "\"regulator\": \"<rule or regulator, or none found>\", \"overlap\": \"<register code and why, or none>\", "
        "\"fills\": [\"tef\", \"vuln\"], \"needs\": [\"<missing data>\"], \"tef\": [min, likely, max], "
        "\"vuln\": [min, likely, max], \"primary\": [min, likely, max], \"secondary\": [min, likely, max]}",
        "Finish with a say action that explains your answer in plain words.",
    ])


def _control_effect_prompt(d: dict, basis: dict, control: dict) -> str:
    """Ask for better risk-reduction values for one control that already exists."""
    return "\n".join([
        f"Control {control.get('code', '')}: {control.get('name', '')} (status {control.get('status', '')})".strip(),
        f"Description: {control.get('description') or 'none'}",
        f"Effect used today: fewer attempts {_pct(control.get('tef_red'))}, fewer successes "
        f"{_pct(control.get('vuln_red'))}, smaller loss {_pct(control.get('lm_red'))}.",
        f"Used in {control.get('used_in', 0)} scenario(s).",
        "",
        f"Scenario {d.get('code', '')}: {d.get('name', '')}".strip(),
        f"Description: {d.get('description') or 'none'}".strip(),
        "",
        *_org_block(basis),
        "",
        "Task: suggest the effect of this control for this organisation, as three shares between 0 and 1: how much "
        "of the event frequency, of the vulnerability and of the loss the control removes when it works. Judge from "
        "the organisation context and the assets above, and from what this control actually does. Do not copy a "
        "generic figure. If the context is thin, say which facts to add first and set confidence to low. Use tools to "
        "look for evidence before you propose a value. A person approves the change, so you never change data "
        "yourself. Finish with a say action that explains your answer in plain words.",
        "",
        "control.propose_change args: {\"control_id\": \"" + str(control.get("id", "")) + "\", "
        "\"tef_red\": 0.1, \"vuln_red\": 0.4, \"lm_red\": 0.1, \"reason\": \"<one line>\"}",
    ])


@app.get("/ai/nist-controls")
def nist_controls(scenario_id: str | None = None, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """A short list of NIST controls that fit one scenario, or the first controls of the catalogue."""
    text = ""
    if scenario_id:
        d = store.detail(ctx.conn, ctx.org_id, scenario_id)  # type: ignore[arg-type]
        if d:
            text = f"{d.get('name', '')} {d.get('description', '')}"
    return nist.pick(text, 8)


class AgentAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    scenario_id: str | None = Field(default=None, max_length=64)


@app.post("/api/agent/ask")
def agent_ask(body: AgentAskIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    """One question for the agent. It reads the organisation's facts, may propose changes for a person, and explains."""
    basis = store.context_basis(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
    register = store.list_scenarios(ctx.conn, ctx.org_id, False)  # type: ignore[arg-type]
    controls = store.list_controls(ctx.conn, ctx.org_id, False)  # type: ignore[arg-type]
    d = store.detail(ctx.conn, ctx.org_id, body.scenario_id) if body.scenario_id else None  # type: ignore[arg-type]
    if body.scenario_id and not d:
        raise HTTPException(404, "Scenario not found")
    try:
        client = providers.build_model(timeout=SUGGEST_CALL_SECONDS,
                                       deadline=time.monotonic() + SUGGEST_BUDGET_SECONDS)
    except providers.ProviderNotConfigured as e:
        raise HTTPException(400, str(e))
    found = load_skills(os.environ.get("SKILLS_DIR", "skills"))
    tools = default_registry()

    def lookup(actor: Actor, query: str = "", id: str | None = None, control_id: str | None = None, code: str | None = None) -> list[dict]:
        """Find controls in the library that match the words in query, or a single control by id or code."""
        # Resolve the aliases: models use id, control_id or code. A person gets the same result.
        want_id = id or control_id
        words = set(re.findall(r"[a-z0-9-]+", query.lower()))
        if code:
            words.add(code.lower())
        rows = store.list_controls(ctx.conn, ctx.org_id, False)  # type: ignore[arg-type]
        if want_id:
            rows = [c for c in rows if c["id"] == want_id]
        if code:
            rows = [c for c in rows if c["code"].lower() == code.lower()]
        def score(c: dict) -> int:
            text = f"{c['code']} {c['name']} {c['description']}".lower()
            return len(words & set(re.findall(r"[a-z0-9-]+", text)))
        return [{"id": c["id"], "code": c["code"], "name": c["name"], "status": c["status"],
                 "tef_red": c["tef_red"], "vuln_red": c["vuln_red"], "lm_red": c["lm_red"]}
                for c in sorted(rows, key=score, reverse=True)[:5]]

    tools.register(Tool("control.lookup", lookup, description="Find controls in this organisation's library"))
    tools.register(Tool("asset.insights", lambda actor, **kw: store.context_basis(ctx.conn, ctx.org_id),  # type: ignore[arg-type]
                        description="Read the organisation context and assets"))
    search_ready = True
    try:
        tools = research_registry(providers.build_search_provider(), reg=tools)
    except providers.ProviderNotConfigured:
        search_ready = False
    harness = Harness(found, tools, client, {str(ctx.org_id): set(found)}, max_steps=SUGGEST_MAX_STEPS + 1)
    try:
        out = harness.run(Actor(ctx.user_id, str(ctx.org_id), ctx.role or "viewer"),  # type: ignore[arg-type]
                          _agent_prompt(basis, register, controls, d, body.question.strip()))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    proposals = store.propose_changes(ctx, [{"tool": c.tool, "args": c.args} for c in out.pending])
    return {"messages": out.messages,
            "suggestions": [{"kind": s.kind, "target": s.target, "value": s.value, "confidence": s.confidence,
                             "basis": [{"source_type": b.source_type, "reference": b.reference, "note": b.note,
                                        "url": b.url, "retrieved_at": b.retrieved_at} for b in s.basis],
                             "gaps": s.gaps} for s in out.suggestions],
            "pending": proposals, "trace": _agent_trace(harness.audit),
            "denied": [{"tool": tool, "reason": reason} for tool, reason in out.denied],
            "search_ready": search_ready}


@app.post("/ai/suggest-risks")
def ai_suggest_risks(ctx: Ctx = Depends(require_analyst)) -> dict:
    """Propose risks worth assessing. Nothing is created here: a person drafts or dismisses each candidate."""
    basis = store.context_basis(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
    register = store.list_scenarios(ctx.conn, ctx.org_id, False)  # type: ignore[arg-type]
    controls = store.list_controls(ctx.conn, ctx.org_id, False)  # type: ignore[arg-type]
    try:
        client = providers.build_model(timeout=SUGGEST_CALL_SECONDS,
                                       deadline=time.monotonic() + SUGGEST_BUDGET_SECONDS)
    except providers.ProviderNotConfigured as e:
        raise HTTPException(400, str(e))
    found = load_skills(os.environ.get("SKILLS_DIR", "skills"))
    tools = default_registry()
    search_ready = True
    try:
        tools = research_registry(providers.build_search_provider(), reg=tools)
    except providers.ProviderNotConfigured:
        search_ready = False
    harness = Harness(found, tools, client, {str(ctx.org_id): set(found)}, max_steps=SUGGEST_MAX_STEPS + 1)
    try:
        out = harness.run(Actor(ctx.user_id, str(ctx.org_id), ctx.role or "viewer"),  # type: ignore[arg-type]
                          _risks_prompt(basis, register, controls))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    items = [{"args": c.args} for c in out.pending if c.tool == "risk.propose_candidate"]
    candidates = store.save_risk_candidates(ctx, items)
    return {"candidates": candidates, "messages": out.messages,
            "denied": [{"tool": tool, "reason": reason} for tool, reason in out.denied],
            "search_ready": search_ready}


@app.get("/risk-candidates")
def list_risk_candidates(ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """The risks the AI proposed, newest first. Drafted and dismissed ones stay for the record."""
    return store.list_risk_candidates(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


@app.post("/risk-candidates/{candidate_id}/draft", status_code=201)
def draft_risk_candidate(candidate_id: int, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Turn one candidate into a draft scenario. Its four ranges stay ai_unreviewed until a person checks them."""
    return store.draft_risk_candidate(ctx, candidate_id)


@app.post("/risk-candidates/{candidate_id}/dismiss")
def dismiss_risk_candidate(candidate_id: int, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Throw one candidate away. Nothing is created."""
    return store.dismiss_risk_candidate(ctx, candidate_id)


@app.get("/scenarios/{scenario_id}/health")
def scenario_health(scenario_id: str, ctx: Ctx = Depends(get_ctx)) -> dict:
    """Deterministic checks on one scenario. Fix items block submission. Code decides these, not the AI."""
    out = store.health(ctx.conn, ctx.org_id, scenario_id)  # type: ignore[arg-type]
    if out is None:
        raise HTTPException(404, "Scenario not found")
    return out


@app.post("/ai/suggest")
def ai_suggest(body: SuggestIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Run the agent on one scenario and return its suggestions, with the basis for each one."""
    d = store.detail(ctx.conn, ctx.org_id, body.scenario_id)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    basis = store.context_basis(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
    control = None
    if body.focus == "control_effect":
        if not body.control_id:
            raise HTTPException(422, "Choose a control first.")
        control = store.get_control(ctx.conn, ctx.org_id, body.control_id)  # type: ignore[arg-type]
        if not control:
            raise HTTPException(404, "Control not found")
    if body.focus == "controls":
        prompt = _controls_prompt(d, basis)
    elif body.focus == "control_effect" and control:
        prompt = _control_effect_prompt(d, basis, control)
    else:
        prompt = _scenario_prompt(d, basis)
    try:
        client = providers.build_model(timeout=SUGGEST_CALL_SECONDS,
                                       deadline=time.monotonic() + SUGGEST_BUDGET_SECONDS)
    except providers.ProviderNotConfigured as e:
        raise HTTPException(400, str(e))
    found = load_skills(os.environ.get("SKILLS_DIR", "skills"))
    # Write tools are enabled: the harness never applies them, it queues a proposal that a person decides on.
    tools = default_registry()
    search_ready = True
    try:
        tools = research_registry(providers.build_search_provider(), reg=tools)
    except providers.ProviderNotConfigured:
        search_ready = False  # suggestions still work; they just cannot cite web sources
    harness = Harness(found, tools, client, {str(ctx.org_id): set(found)}, max_steps=SUGGEST_MAX_STEPS)
    try:
        out = harness.run(Actor(ctx.user_id, str(ctx.org_id), ctx.role or "viewer"), prompt)  # type: ignore[arg-type]
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    proposals = store.propose_changes(ctx, [{"tool": c.tool, "args": c.args} for c in out.pending])
    inputs: list[dict] = []
    effects: list[dict] = []
    if body.focus == "inputs":
        inputs = store.save_suggestions(ctx, body.scenario_id, _input_suggestion_rows(d, out, proposals))
    elif body.focus == "control_effect" and control:
        item = _control_effect_item(control, proposals)
        effects = store.save_control_suggestions(ctx, body.scenario_id, [item] if item else []) if item \
            else store.list_control_effects(ctx.conn, ctx.org_id, body.scenario_id) or []
    return {
        "inputs": inputs,
        "control_effects": effects,
        "messages": out.messages,
        "suggestions": [{"kind": s.kind, "target": s.target, "value": s.value, "confidence": s.confidence,
                         "basis": [{"source_type": b.source_type, "reference": b.reference, "note": b.note,
                                    "url": b.url, "retrieved_at": b.retrieved_at} for b in s.basis],
                         "gaps": s.gaps} for s in out.suggestions],
        "rejected": [{"target": s.target, "reason": reason} for s, reason in out.rejected],
        "pending": proposals,
        "denied": [{"tool": tool, "reason": reason} for tool, reason in out.denied],
        "search_ready": search_ready,
    }


def _suggestions(ctx: Ctx, scenario_id: str) -> list[dict]:
    if not store.detail(ctx.conn, ctx.org_id, scenario_id):  # type: ignore[arg-type]
        raise HTTPException(404, "Scenario not found")
    return store.list_suggestions(ctx.conn, ctx.org_id, scenario_id)  # type: ignore[arg-type]


@app.get("/scenarios/{scenario_id}/suggestions")
def list_scenario_suggestions(scenario_id: str, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """The newest AI suggestion for each of the four inputs, with its basis. Empty if the AI has not run yet."""
    return _suggestions(ctx, scenario_id)


@app.post("/ai/suggestions/{suggestion_id}/accept")
def accept_suggestion(suggestion_id: int, ctx: Ctx = Depends(require_analyst)) -> list[dict]:
    """Apply one suggested range. A person must do this; the AI never saves a value by itself."""
    return store.decide_suggestion(ctx, suggestion_id, True)


@app.post("/ai/suggestions/{suggestion_id}/reject")
def reject_suggestion(suggestion_id: int, ctx: Ctx = Depends(require_analyst)) -> list[dict]:
    """Throw one suggested range away. Nothing is changed."""
    return store.decide_suggestion(ctx, suggestion_id, False)


@app.post("/scenarios/{scenario_id}/factors/{factor}/accept")
def accept_ai_value(scenario_id: str, factor: str, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Accept an AI-filled value as it is. The numbers stay the same; the origin becomes ai_accepted."""
    return store.accept_ai_value(ctx, scenario_id, factor)


# ---- control effects for one scenario ---------------------------------------------------------------------------------
@app.get("/scenarios/{scenario_id}/control-effects")
def list_control_effects(scenario_id: str, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """Every linked control with its effect, its origin, its sources and any AI suggestion. Empty if none are linked."""
    rows = store.list_control_effects(ctx.conn, ctx.org_id, scenario_id)  # type: ignore[arg-type]
    if rows is None:
        raise HTTPException(404, "Scenario not found")
    return rows


@app.post("/ai/control-effects/{suggestion_id}/accept")
def accept_control_effect(suggestion_id: int, ctx: Ctx = Depends(require_analyst)) -> list[dict]:
    """Apply one suggested effect to this scenario's control link. The library value does not change."""
    return store.decide_control_suggestion(ctx, suggestion_id, True)


@app.post("/ai/control-effects/{suggestion_id}/reject")
def reject_control_effect(suggestion_id: int, ctx: Ctx = Depends(require_analyst)) -> list[dict]:
    """Throw one suggested effect away. Nothing is changed."""
    return store.decide_control_suggestion(ctx, suggestion_id, False)


class EvidenceLinkIn(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=64)


@app.post("/scenarios/{scenario_id}/controls/{control_id}/evidence")
def attach_control_evidence(scenario_id: str, control_id: str, body: EvidenceLinkIn,
                            ctx: Ctx = Depends(require_analyst)) -> list[dict]:
    """Attach one source from the evidence library to one control link in this scenario."""
    return store.attach_control_evidence(ctx, scenario_id, control_id, body.evidence_id)


@app.delete("/scenarios/{scenario_id}/controls/{control_id}/evidence/{evidence_id}")
def detach_control_evidence(scenario_id: str, control_id: str, evidence_id: str,
                            ctx: Ctx = Depends(require_analyst)) -> list[dict]:
    """Remove one source from one control link. The source stays in the evidence library."""
    return store.detach_control_evidence(ctx, scenario_id, control_id, evidence_id)


# ---- AI proposals: a person approves or rejects each change the AI proposed -------------------------------------------------
@app.get("/ai/changes")
def list_ai_changes(status: str | None = None, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """Every AI proposal for this organisation, newest first. status= may be pending, approved or rejected."""
    if status not in (None, "pending", "approved", "rejected"):
        raise HTTPException(422, "status must be pending, approved or rejected")
    return store.list_ai_changes(ctx.conn, ctx.org_id, status)  # type: ignore[arg-type]


@app.post("/ai/changes/{change_id}/approve")
def approve_ai_change(change_id: int, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Apply one proposal. Analysts and admins only. A rejected or approved proposal cannot be decided again."""
    return store.decide_ai_change(ctx, change_id, True)


@app.post("/ai/changes/{change_id}/reject")
def reject_ai_change(change_id: int, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Throw one proposal away. Nothing is changed."""
    return store.decide_ai_change(ctx, change_id, False)


class ImportIn(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1, max_length=14_000_000)  # about 10 MB of file


class ImportStepIn(BaseModel):
    step: int = Field(ge=1, le=6)


@app.post("/imports", status_code=201)
def create_import(body: ImportIn, ctx: Ctx = Depends(require_admin)) -> dict:
    """Read a workbook and keep a preview. This changes no settings, controls or scenarios."""
    if not body.filename.lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(422, "Choose an .xlsx workbook.")
    try:
        raw = workbook_reader.decode_file(body.content_base64)
        preview = workbook_reader.preview_workbook(raw)
    except workbook_reader.WorkbookError as e:
        raise HTTPException(422, str(e))
    return store.save_import_job(ctx, body.filename, preview)


@app.get("/imports")
def list_imports(ctx: Ctx = Depends(require_admin)) -> list[dict]:
    """Recent imports, newest first. A preview job can be resumed at its saved step."""
    return store.list_import_jobs(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


@app.get("/imports/{job_id}")
def get_import(job_id: int, ctx: Ctx = Depends(require_admin)) -> dict:
    out = store.get_import_job(ctx.conn, ctx.org_id, job_id)  # type: ignore[arg-type]
    if not out:
        raise HTTPException(404, "Import not found")
    return out


@app.patch("/imports/{job_id}")
def save_import_step(job_id: int, body: ImportStepIn, ctx: Ctx = Depends(require_admin)) -> dict:
    """Keep the wizard step, so a person can close the page and continue later."""
    return store.set_import_step(ctx, job_id, body.step)


@app.post("/imports/{job_id}/import")
def run_import(job_id: int, ctx: Ctx = Depends(require_admin)) -> dict:
    """Apply the preview in one transaction. File rows that cannot be used are reported, not forced in."""
    return store.run_import(ctx, job_id)


@app.get("/skills")
def skills(ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    found = load_skills(os.environ.get("SKILLS_DIR", "skills"))
    return [{"name": s.name, "description": s.description, "tools": list(s.tools)} for s in found.values()]


@app.post("/simulate")
def simulate_endpoint(req: SimulateIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    try:
        return simcore.run(req.scenario.model_dump(), req.n, req.seed, req.dist, req.appetite, req.cases)
    except ValueError as e:
        raise HTTPException(422, str(e))
