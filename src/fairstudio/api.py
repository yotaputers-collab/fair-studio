"""HTTP API (phase 1): health checks, skill list and the simulation engine.
Authentication is a single shared API key for now (X-API-Key). Real user login, organisations and roles come next."""
from __future__ import annotations

import hmac
import os
import secrets
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .agent.skills import load_skills
from .engine import ENGINE_VERSION, Control, Range3, Scenario, draw, annual_losses, reductions_for, sensitivity, Result

app = FastAPI(title="FAIR Studio API", version=ENGINE_VERSION)

Triple = list[float]


def require_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = os.environ.get("API_KEY", "")
    if not expected:
        raise HTTPException(503, "API_KEY is not configured")
    if not x_api_key or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        raise HTTPException(401, "invalid API key")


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


@app.get("/skills", dependencies=[Depends(require_key)])
def skills() -> list[dict]:
    found = load_skills(os.environ.get("SKILLS_DIR", "skills"))
    return [{"name": s.name, "description": s.description, "tools": list(s.tools)} for s in found.values()]


@app.post("/simulate", dependencies=[Depends(require_key)])
def simulate_endpoint(req: SimulateIn) -> dict:
    s = req.scenario
    try:
        scenario = Scenario(s.id, s.name, Range3(*s.tef), Range3(*s.vuln), Range3(*s.primary), Range3(*s.secondary),
                            tuple(Control(**c.model_dump()) for c in s.controls))
    except ValueError as e:
        raise HTTPException(422, str(e))
    seed = req.seed if req.seed is not None else secrets.randbelow(2**31)
    d = draw(scenario, req.n, seed, req.dist)
    results = {c: Result(annual_losses(d, *reductions_for(scenario.controls, c))) for c in req.cases}
    out = {"engine_version": ENGINE_VERSION, "distribution": req.dist, "n": req.n, "seed": seed,
           "results": {c: r.summary(req.appetite) for c, r in results.items()}}
    if "current" in results:
        out["exceedance_current"] = results["current"].exceedance_curve(40)
        out["sensitivity_current"] = sensitivity(d, results["current"].losses)
    return out
