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
from . import nist, providers, simcore, store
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
    return {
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
