"""HTTP API: health checks, sign-in, organisations and members, skill list and the simulation engine.
Access is by session cookie (see auth.py). State-changing requests must carry the header X-Requested-With: fairstudio,
which a web page on another site cannot add (cross-site request protection)."""
from __future__ import annotations

import os
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .agent.skills import load_skills
from . import providers, simcore
from .auth import Ctx, get_ctx, require_analyst
from .routes import auth_router, orgs_router
from .routes_data import controls_router, dashboard_router, evidence_router, scenarios_router, settings_router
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
    """Which model and search provider are set in .env. No secret is returned."""
    return providers.ai_status()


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
