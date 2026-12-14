"""Endpoints: organisation settings, control library, scenarios (versioned), saved runs, dashboard."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from . import store
from .auth import Ctx, get_ctx, require_admin, require_analyst, require_reviewer

Status = Literal["implemented", "partial", "not_implemented"]
Dist = Literal["triangular", "uniform", "pert"]
Triple = list[float]
Frac = Field(ge=0, le=1)

settings_router = APIRouter(prefix="/orgs/current", tags=["settings"])
context_router = APIRouter(prefix="/orgs/current", tags=["context"])
assets_router = APIRouter(prefix="/assets", tags=["assets"])
controls_router = APIRouter(prefix="/controls", tags=["controls"])
scenarios_router = APIRouter(prefix="/scenarios", tags=["scenarios"])
evidence_router = APIRouter(prefix="/evidence", tags=["evidence"])
dashboard_router = APIRouter(tags=["dashboard"])


# ---- risk projects -------------------------------------------------------------------------------------------------
# A project is one complete risk assessment, with a name, for one year.
risk_projects_router = APIRouter(prefix="/risk-projects", tags=["risk-projects"])


class RiskProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    year: int = Field(ge=2000, le=2100)
    risk_score: float = Field(ge=0)
    note: str = Field(default="", max_length=1000)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class RiskProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    year: int | None = Field(default=None, ge=2000, le=2100)
    risk_score: float | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


@risk_projects_router.post("", status_code=201)
def create_risk_project(body: RiskProjectIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Save one risk project. A person must approve each one."""
    return store.create_risk_project(ctx, body.name, body.year, body.risk_score, body.note)


@risk_projects_router.get("")
def list_risk_projects(ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """Every project of this organisation, newest year first. The trends report reads them."""
    return store.list_risk_projects(ctx.conn, ctx.org_id)


@risk_projects_router.patch("/{project_id}")
def update_risk_project(project_id: str, body: RiskProjectPatch, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.update_risk_project(ctx, project_id, body.model_dump(exclude_unset=True))


@risk_projects_router.delete("/{project_id}")
def delete_risk_project(project_id: str, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.delete_risk_project(ctx, project_id)


# ---- settings ------------------------------------------------------------------------------------------------------
class SettingsIn(BaseModel):
    appetite_annual: float = Field(ge=0, le=1e15)
    iterations: int = Field(ge=100, le=200_000)
    distribution: Dist
    approval_valid_months: int = Field(ge=1, le=120)
    level_medium: float = Field(ge=0, le=1e15)
    level_high: float = Field(ge=0, le=1e15)
    level_critical: float = Field(ge=0, le=1e15)
    partial_coverage: float = Frac
    include_drafts: bool

    @model_validator(mode="after")
    def ordered(self) -> "SettingsIn":
        if not (self.level_medium <= self.level_high <= self.level_critical):
            raise ValueError("Risk levels must rise: Medium, then High, then Critical")
        return self


@settings_router.get("/settings")
def get_settings(ctx: Ctx = Depends(get_ctx)) -> dict:
    return store.get_settings(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


@settings_router.put("/settings")
def put_settings(body: SettingsIn, ctx: Ctx = Depends(require_admin)) -> dict:
    return store.save_settings(ctx, body.model_dump())


# ---- organisation context and assets -------------------------------------------------------------------------------
class ContextIn(BaseModel):
    sector: str = Field(default="", max_length=120)
    size_band: str = Field(default="", max_length=20)
    countries: str = Field(default="", max_length=200)
    regulations: str = Field(default="", max_length=1000)
    crown_jewels: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=2000)

    @field_validator("sector", "countries", "regulations", "crown_jewels", "notes")
    @classmethod
    def trimmed(cls, v: str) -> str:
        return v.strip()

    @field_validator("size_band")
    @classmethod
    def known_band(cls, v: str) -> str:
        v = v.strip()
        if v and v not in store.SIZE_BANDS:
            raise ValueError("Use one of: " + ", ".join(store.SIZE_BANDS) + ", or leave it blank")
        return v


@context_router.get("/context")
def get_context(ctx: Ctx = Depends(get_ctx)) -> dict:
    """The organisation profile: sector, size, countries, rules that apply, and what matters most."""
    return store.get_context(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


@context_router.put("/context")
def put_context(body: ContextIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Save the profile. Analysts and admins only. AI suggestions read it."""
    return store.save_context(ctx, body.model_dump())


class AssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    criticality: Literal["", "low", "medium", "high", "critical"] = ""
    data_held: str = Field(default="", max_length=300)
    exposure: Literal["internal", "internet_facing", "vendor_hosted"] | None = None
    notes: str = Field(default="", max_length=500)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v

    @field_validator("data_held", "notes")
    @classmethod
    def trimmed(cls, v: str) -> str:
        return v.strip()


class AssetPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    criticality: Literal["", "low", "medium", "high", "critical"] | None = None
    data_held: str | None = Field(default=None, max_length=300)
    exposure: Literal["internal", "internet_facing", "vendor_hosted"] | None = None
    notes: str | None = Field(default=None, max_length=500)
    archived: bool | None = None


@assets_router.get("")
def list_assets(include_archived: bool = False, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """The asset inventory of this organisation, by name."""
    return store.list_assets(ctx.conn, ctx.org_id, include_archived)  # type: ignore[arg-type]


@assets_router.post("", status_code=201)
def create_asset(body: AssetIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.create_asset(ctx, body.model_dump())


@assets_router.patch("/{asset_id}")
def patch_asset(asset_id: str, body: AssetPatch, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.update_asset(ctx, asset_id, body.model_dump(exclude_unset=True))


# ---- control library -----------------------------------------------------------------------------------------------
class ControlSave(BaseModel):
    project_id: str | None = None
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    status: Status = "not_implemented"
    tef_red: float = Field(default=0, ge=0, le=1)
    vuln_red: float = Field(default=0, ge=0, le=1)
    lm_red: float = Field(default=0, ge=0, le=1)
    coverage: float | None = Field(default=None, ge=0, le=1)
    cost: float | None = Field(default=None, ge=0, le=1e15)

    @field_validator("code", "name")
    @classmethod
    def trimmed(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ControlPatch(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    status: Status | None = None
    tef_red: float | None = Field(default=None, ge=0, le=1)
    vuln_red: float | None = Field(default=None, ge=0, le=1)
    lm_red: float | None = Field(default=None, ge=0, le=1)
    coverage: float | None = Field(default=None, ge=0, le=1)
    cost: float | None = Field(default=None, ge=0, le=1e15)
    archived: bool | None = None


@controls_router.get("")
def list_controls(include_archived: bool = False, project_id: str | None = None, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """The control library of one project. Without a project, every project of the organisation."""
    return store.list_controls(ctx.conn, ctx.org_id, include_archived, project_id)  # type: ignore[arg-type]


@controls_router.post("", status_code=201)
def create_control(body: ControlSave, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.create_control(ctx, body.model_dump())


@controls_router.patch("/{control_id}")
def patch_control(control_id: str, body: ControlPatch, ctx: Ctx = Depends(require_analyst)) -> dict:
    # fields sent as null clear optional values (coverage, cost); omitted fields stay as they are
    return store.update_control(ctx, control_id, body.model_dump(exclude_unset=True))


# ---- scenarios -----------------------------------------------------------------------------------------------------
class Link(BaseModel):
    control_id: str = Field(max_length=64)
    tef_red: float | None = Field(default=None, ge=0, le=1)
    vuln_red: float | None = Field(default=None, ge=0, le=1)
    lm_red: float | None = Field(default=None, ge=0, le=1)
    note: str = Field(default="", max_length=500)


class ScenarioSave(BaseModel):
    project_id: str | None = None
    code: str | None = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    tef: Triple = Field(min_length=3, max_length=3)
    vuln: Triple = Field(min_length=3, max_length=3)
    primary: Triple = Field(min_length=3, max_length=3)
    secondary: Triple = Field(min_length=3, max_length=3)
    controls: list[Link] = Field(default_factory=list, max_length=60)
    version: int | None = None  # the version you opened: needed when saving changes to an existing scenario

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v.strip()


class ArchiveIn(BaseModel):
    archived: bool


class RunIn(BaseModel):
    n: int | None = Field(default=None, ge=100, le=200_000)
    seed: int | None = Field(default=None, ge=0, lt=2**31)
    dist: Dist | None = None
    appetite: float | None = Field(default=None, ge=0)


@scenarios_router.get("")
def list_scenarios(include_archived: bool = False, project_id: str | None = None, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """The risk register of one project. Without a project, every project of the organisation."""
    return store.list_scenarios(ctx.conn, ctx.org_id, include_archived, project_id)  # type: ignore[arg-type]


@scenarios_router.post("", status_code=201)
def create_scenario(body: ScenarioSave, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.save_scenario(ctx, body.model_dump(), None)


@scenarios_router.get("/{scenario_id}")
def get_scenario(scenario_id: str, ctx: Ctx = Depends(get_ctx)) -> dict:
    d = store.detail(ctx.conn, ctx.org_id, scenario_id)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    return d


@scenarios_router.put("/{scenario_id}")
def save_scenario(scenario_id: str, body: ScenarioSave, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.save_scenario(ctx, body.model_dump(), scenario_id)


@scenarios_router.post("/{scenario_id}/duplicate", status_code=201)
def duplicate(scenario_id: str, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.duplicate_scenario(ctx, scenario_id)


@scenarios_router.patch("/{scenario_id}")
def archive(scenario_id: str, body: ArchiveIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.set_archived(ctx, scenario_id, body.archived)


@scenarios_router.post("/{scenario_id}/run")
def run(scenario_id: str, body: RunIn, ctx: Ctx = Depends(require_analyst)) -> dict:
    return store.run_scenario(ctx, scenario_id, body.n, body.seed, body.dist, body.appetite)


class ReviewIn(BaseModel):
    decision: Literal["approved", "changes_requested", "rejected"]
    comment: str = Field(default="", max_length=2000)


@scenarios_router.post("/{scenario_id}/submit")
def submit_for_review(scenario_id: str, ctx: Ctx = Depends(require_analyst)) -> dict:
    """Send a scenario to a reviewer. Analysts and admins only."""
    return store.submit_scenario(ctx, scenario_id)


@scenarios_router.post("/{scenario_id}/review")
def review(scenario_id: str, body: ReviewIn, ctx: Ctx = Depends(require_reviewer)) -> dict:
    """Approve, ask for changes, or reject the current version. Reviewer or admin only, and not your own scenario."""
    return store.review_scenario(ctx, scenario_id, body.decision, body.comment)


@scenarios_router.get("/{scenario_id}/runs")
def runs(scenario_id: str, ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    return store.list_runs(ctx.conn, ctx.org_id, scenario_id)  # type: ignore[arg-type]


@scenarios_router.get("/{scenario_id}/runs/{run_id}")
def one_run(scenario_id: str, run_id: str, ctx: Ctx = Depends(get_ctx)) -> dict:
    r = store.get_run(ctx.conn, ctx.org_id, scenario_id, run_id)  # type: ignore[arg-type]
    if not r:
        raise HTTPException(404, "Run not found")
    return r


# ---- evidence library -----------------------------------------------------------------------------------------------
@evidence_router.get("")
def list_evidence(ctx: Ctx = Depends(get_ctx)) -> list[dict]:
    """Every source in this organisation's evidence library, newest first."""
    return store.list_evidence(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


# ---- dashboard -----------------------------------------------------------------------------------------------------
@dashboard_router.get("/dashboard")
def dashboard(include_drafts: bool | None = None, project_id: str | None = None, ctx: Ctx = Depends(get_ctx)) -> dict:
    """The portfolio of one project. Without a project, every project of the organisation."""
    return store.dashboard(ctx.conn, ctx.org_id, include_drafts, project_id)  # type: ignore[arg-type]
