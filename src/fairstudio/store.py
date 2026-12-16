"""Reading and writing settings, the control library, scenarios (versioned), runs and the portfolio dashboard.
All functions run on the request's connection, which is already scoped to one organisation (row-level security).
"""
from __future__ import annotations

import hashlib
import re
import uuid
from decimal import Decimal
from typing import Any

import psycopg
from fastapi import HTTPException
from psycopg.types.json import Jsonb

from . import simcore
from .auth import Ctx
from .engine import Result

FACTORS = ("tef", "vuln", "primary", "secondary")
DEFAULT_SETTINGS: dict[str, Any] = {
    "appetite_annual": 50_000_000.0, "iterations": 10_000, "distribution": "triangular", "approval_valid_months": 12,
    "level_medium": 50_000_000.0, "level_high": 200_000_000.0, "level_critical": 400_000_000.0,
    "partial_coverage": 0.5, "include_drafts": True,
}


def f(x: Any) -> Any:
    return float(x) if isinstance(x, Decimal) else x


def as_uuid(value: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise HTTPException(404, "Not found")


def audit(ctx: Ctx, type_: str, detail: dict) -> None:
    ctx.conn.execute("INSERT INTO audit_log (org_id, user_id, type, detail) VALUES (%s, %s, %s, %s)",
                     (ctx.org_id, ctx.user_id, type_, Jsonb(detail)))


# ---- settings ------------------------------------------------------------------------------------------------------
def get_settings(conn: psycopg.Connection, org_id: str) -> dict:
    r = conn.execute("""SELECT appetite_annual, iterations, distribution, approval_valid_months, level_medium, level_high,
                               level_critical, partial_coverage, include_drafts FROM org_settings WHERE org_id = %s""", (org_id,)).fetchone()
    out = dict(DEFAULT_SETTINGS)
    if r:
        out.update({k: f(v) for k, v in r.items() if v is not None})
    return out


def save_settings(ctx: Ctx, s: dict) -> dict:
    cols = list(DEFAULT_SETTINGS)
    ctx.conn.execute(
        f"INSERT INTO org_settings (org_id, {', '.join(cols)}) VALUES (%s, {', '.join(['%s'] * len(cols))}) "
        f"ON CONFLICT (org_id) DO UPDATE SET {', '.join(f'{c} = EXCLUDED.{c}' for c in cols)}",
        [ctx.org_id] + [s[c] for c in cols])
    audit(ctx, "settings_updated", s)
    return get_settings(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


def level_for(residual: float, st: dict) -> str:
    if residual > st["level_critical"]:
        return "CRITICAL"
    if residual > st["level_high"]:
        return "HIGH"
    if residual > st["level_medium"]:
        return "MEDIUM"
    return "LOW"


def controls_level_label(controls: list[dict]) -> tuple[str, str]:
    """A short label for how many of the linked controls are in place, and a note for the dashboard."""
    total = len(controls)
    if not total:
        return "None", "No controls linked"
    full = sum(1 for c in controls if c.get("status") == "implemented")
    partial = sum(1 for c in controls if c.get("status") == "partial")
    share = (full + 0.5 * partial) / total
    label = "Good" if share >= 0.9 else "Fair" if share >= 0.4 else "Weak"
    note = f"{full} of {total} in place" if not partial else f"{full} of {total} in place, {partial} partly"
    return label, note


# ---- organisation context and assets -------------------------------------------------------------------------------
# Who the organisation is, and what it holds. Most AI suggestions are judged against these two.
CONTEXT_FIELDS = ("sector", "size_band", "countries", "regulations", "crown_jewels", "notes")
SIZE_BANDS = ("micro", "small", "medium", "large", "enterprise")
CRITICALITIES = ("low", "medium", "high", "critical")
EXPOSURES = ("internal", "internet_facing", "vendor_hosted")


def get_context(conn: psycopg.Connection, org_id: str) -> dict:
    r = conn.execute(
        """SELECT c.sector, c.size_band, c.countries, c.regulations, c.crown_jewels, c.notes, c.updated_at,
                  u.name AS updated_by
           FROM org_context c LEFT JOIN users u ON u.id = c.updated_by WHERE c.org_id = %s""", (org_id,)).fetchone()
    if not r:
        return {**{k: "" for k in CONTEXT_FIELDS}, "updated_at": None, "updated_by": ""}
    return {**{k: r[k] for k in CONTEXT_FIELDS}, "updated_at": r["updated_at"].isoformat(), "updated_by": r["updated_by"] or ""}


def save_context(ctx: Ctx, p: dict) -> dict:
    cols = list(CONTEXT_FIELDS)
    ctx.conn.execute(
        f"INSERT INTO org_context (org_id, updated_by, {', '.join(cols)}) VALUES (%s, %s, {', '.join(['%s'] * len(cols))}) "
        f"ON CONFLICT (org_id) DO UPDATE SET {', '.join(f'{c} = EXCLUDED.{c}' for c in cols)}, "
        "updated_by = EXCLUDED.updated_by, updated_at = now()",
        [ctx.org_id, ctx.user_id] + [p[c] for c in cols])
    audit(ctx, "context_updated", {c: p[c] for c in cols if p[c]})
    return get_context(ctx.conn, ctx.org_id)  # type: ignore[arg-type]


def asset_dict(r: dict) -> dict:
    return {"id": str(r["id"]), "name": r["name"], "criticality": r["criticality"] or "", "data_held": r["data_held"] or "",
            "exposure": r["exposure"], "notes": r["notes"], "archived": r["archived"], "updated_at": r["updated_at"].isoformat()}


def list_assets(conn: psycopg.Connection, org_id: str, include_archived: bool = False) -> list[dict]:
    rows = conn.execute("SELECT * FROM assets WHERE org_id = %s AND (%s OR NOT archived) ORDER BY lower(name)",
                        (org_id, include_archived)).fetchall()
    return [asset_dict(r) for r in rows]


def get_asset(conn: psycopg.Connection, org_id: str, aid: str) -> dict | None:
    r = conn.execute("SELECT * FROM assets WHERE id = %s AND org_id = %s", (as_uuid(aid), org_id)).fetchone()
    return asset_dict(r) if r else None


def create_asset(ctx: Ctx, p: dict) -> dict:
    row = ctx.conn.execute(
        """INSERT INTO assets (org_id, name, criticality, data_held, exposure, notes, source)
           VALUES (%s, %s, %s, %s, %s, %s, 'manual') RETURNING id""",
        (ctx.org_id, p["name"], p["criticality"], p["data_held"], p["exposure"], p["notes"])).fetchone()
    audit(ctx, "asset_created", {"asset_id": str(row["id"]), "name": p["name"]})
    return get_asset(ctx.conn, ctx.org_id, str(row["id"]))  # type: ignore[index,arg-type,return-value]


def update_asset(ctx: Ctx, aid: str, patch: dict) -> dict:
    cur = get_asset(ctx.conn, ctx.org_id, aid)  # type: ignore[arg-type]
    if not cur:
        raise HTTPException(404, "Asset not found")
    new = {**cur, **patch}
    ctx.conn.execute(
        """UPDATE assets SET name = %s, criticality = %s, data_held = %s, exposure = %s, notes = %s, archived = %s,
                            updated_at = now() WHERE id = %s AND org_id = %s""",
        (new["name"], new["criticality"], new["data_held"], new["exposure"], new["notes"], new["archived"],
         as_uuid(aid), ctx.org_id))
    audit(ctx, "asset_updated", {"asset_id": aid, "name": new["name"],
                                "changed": sorted(k for k in patch if patch[k] != cur.get(k))})
    return get_asset(ctx.conn, ctx.org_id, aid)  # type: ignore[arg-type,return-value]


def context_basis(conn: psycopg.Connection, org_id: str) -> dict:
    """The profile and the asset inventory as the agent reads them: one call, no change to any data."""
    return {"context": get_context(conn, org_id), "assets": list_assets(conn, org_id)}


# ---- control library -----------------------------------------------------------------------------------------------
def control_dict(r: dict) -> dict:
    return {"id": str(r["id"]), "code": r["code"], "name": r["name"], "description": r["description"], "status": r["status"],
            "tef_red": f(r["tef_red"]), "vuln_red": f(r["vuln_red"]), "lm_red": f(r["lm_red"]), "coverage": f(r["coverage"]),
            "cost": f(r["cost"]), "archived": r["archived"], "used_in": r.get("used_in", 0), "updated_at": r["updated_at"].isoformat()}


_USED = """(SELECT count(DISTINCT s.id) FROM scenario_controls sc JOIN scenarios s ON s.id = sc.scenario_id AND sc.version = s.current_version
            AND s.project_id = c.project_id WHERE sc.control_id = c.id AND s.archived_at IS NULL)"""


def list_controls(conn: psycopg.Connection, org_id: str, include_archived: bool, project_id: str | None = None) -> list[dict]:
    """The controls of one project, or of the whole organisation when no project is named."""
    pid = as_uuid(project_id) if project_id else None
    rows = conn.execute(
        f"""SELECT c.*, {_USED} AS used_in FROM controls c
            WHERE c.org_id = %s AND (%s OR NOT c.archived) AND (%s::uuid IS NULL OR c.project_id = %s::uuid)
            ORDER BY c.code""",
        (org_id, include_archived, pid, pid)).fetchall()
    return [control_dict(r) for r in rows]


def get_control(conn: psycopg.Connection, org_id: str, cid: str) -> dict | None:
    r = conn.execute(f"SELECT c.*, {_USED} AS used_in FROM controls c WHERE c.id = %s AND c.org_id = %s", (as_uuid(cid), org_id)).fetchone()
    return control_dict(r) if r else None


def create_control(ctx: Ctx, p: dict, project_id: str | None = None) -> dict:
    """Add one control to a project's library. Without a project, the newest project is used."""
    pid = project_or_default(ctx.conn, ctx.org_id, project_id or p.get("project_id"))
    try:
        row = ctx.conn.execute(
            """INSERT INTO controls (org_id, project_id, code, name, description, status, tef_red, vuln_red, lm_red, coverage, cost)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (ctx.org_id, pid, p["code"], p["name"], p["description"], p["status"], p["tef_red"], p["vuln_red"], p["lm_red"],
             p["coverage"], p["cost"])).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, f"A control with code {p['code']} already exists in this project")
    audit(ctx, "control_created", {"control_id": str(row["id"]), "project_id": pid, "code": p["code"], "status": p["status"]})
    return get_control(ctx.conn, ctx.org_id, str(row["id"]))  # type: ignore[arg-type,return-value]


def update_control(ctx: Ctx, cid: str, patch: dict) -> dict:
    cur = get_control(ctx.conn, ctx.org_id, cid)  # type: ignore[arg-type]
    if not cur:
        raise HTTPException(404, "Control not found")
    new = {**cur, **patch}
    if patch.get("archived") and not cur["archived"] and cur["used_in"]:
        raise HTTPException(409, f"This control is used in {cur['used_in']} scenario(s). Remove it from them, or set its status to Not implemented.")
    try:
        ctx.conn.execute(
            """UPDATE controls SET code = %s, name = %s, description = %s, status = %s, tef_red = %s, vuln_red = %s, lm_red = %s,
                                   coverage = %s, cost = %s, archived = %s, updated_at = now() WHERE id = %s AND org_id = %s""",
            (new["code"], new["name"], new["description"], new["status"], new["tef_red"], new["vuln_red"], new["lm_red"], new["coverage"],
             new["cost"], new["archived"], cid, ctx.org_id))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, f"A control with code {new['code']} already exists")
    if new["status"] != cur["status"]:
        audit(ctx, "control_status_changed", {"control_id": cid, "code": cur["code"], "from": cur["status"], "to": new["status"],
                                              "affects_scenarios": cur["used_in"]})
    else:
        audit(ctx, "control_updated", {"control_id": cid, "code": cur["code"], "changed": sorted(k for k in patch if patch[k] != cur.get(k))})
    return get_control(ctx.conn, ctx.org_id, cid)  # type: ignore[arg-type,return-value]


# ---- risk projects -------------------------------------------------------------------------------------------------
# A project is one complete risk assessment, with a name, for one year.
# The trends report groups projects by year. A person saves every score: the AI never writes one.
def _project_dict(r: dict) -> dict:
    return {"id": str(r["id"]), "name": r["name"], "year": r["year"], "risk_score": float(r["risk_score"]),
            "note": r["note"] or "", "created_by": r.get("created_by_name") or "",
            "created_at": r["created_at"].isoformat(), "updated_at": r["updated_at"].isoformat()}


_PROJECT_SELECT = """SELECT p.id, p.name, p.year, p.risk_score, p.note, p.created_at, p.updated_at, u.name AS created_by_name
                     FROM risk_projects p LEFT JOIN users u ON u.id = p.created_by"""


def list_risk_projects(conn: psycopg.Connection, org_id: str) -> list[dict]:
    """Every project of this organisation, newest year first."""
    rows = conn.execute(f"{_PROJECT_SELECT} WHERE p.org_id = %s ORDER BY p.year DESC, p.name", (org_id,)).fetchall()
    return [_project_dict(r) for r in rows]


def get_risk_project(conn: psycopg.Connection, org_id: str, pid: str) -> dict | None:
    r = conn.execute(f"{_PROJECT_SELECT} WHERE p.id = %s AND p.org_id = %s", (as_uuid(pid), org_id)).fetchone()
    return _project_dict(r) if r else None


def default_project(conn: psycopg.Connection, org_id: str) -> str:
    """The newest project. Makes one if the organisation has none, so a save can always name a project."""
    r = conn.execute("SELECT id FROM risk_projects WHERE org_id = %s ORDER BY year DESC, created_at DESC LIMIT 1",
                     (org_id,)).fetchone()
    if r:
        return str(r["id"])
    row = conn.execute(
        """INSERT INTO risk_projects (org_id, name, year, risk_score, note)
           VALUES (%s, 'Default assessment', EXTRACT(year FROM now())::int, 0,
                   'Made when the first scenario or control was saved.') RETURNING id""",
        (org_id,)).fetchone()
    return str(row["id"])


def project_or_default(conn: psycopg.Connection, org_id: str, project_id: str | None) -> str:
    """Check that the project belongs to this organisation. Without one, use the newest project."""
    if not project_id:
        return default_project(conn, org_id)
    pid = as_uuid(project_id)
    if not conn.execute("SELECT 1 FROM risk_projects WHERE id = %s AND org_id = %s", (pid, org_id)).fetchone():
        raise HTTPException(404, "Project not found")
    return pid


def create_risk_project(ctx: Ctx, name: str, year: int, risk_score: float, note: str = "") -> dict:
    """Save one risk project: a complete assessment with a name and a year."""
    row = ctx.conn.execute(
        """INSERT INTO risk_projects (org_id, name, year, risk_score, note, created_by)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (ctx.org_id, name, year, risk_score, note, ctx.user_id)).fetchone()
    audit(ctx, "risk_project_created", {"project_id": str(row["id"]), "name": name, "year": year,  # type: ignore[index]
                                        "risk_score": risk_score})
    return get_risk_project(ctx.conn, ctx.org_id, str(row["id"]))  # type: ignore[index,return-value]


def update_risk_project(ctx: Ctx, pid: str, patch: dict) -> dict:
    cur = get_risk_project(ctx.conn, ctx.org_id, pid)
    if not cur:
        raise HTTPException(404, "Project not found")
    new = {**cur, **patch}
    ctx.conn.execute(
        """UPDATE risk_projects SET name = %s, year = %s, risk_score = %s, note = %s, updated_at = now()
           WHERE id = %s AND org_id = %s""",
        (new["name"], new["year"], new["risk_score"], new["note"], as_uuid(pid), ctx.org_id))
    audit(ctx, "risk_project_updated", {"project_id": pid, "name": new["name"], "year": new["year"],
                                        "risk_score": new["risk_score"],
                                        "changed": sorted(k for k in patch if patch[k] != cur.get(k))})
    return get_risk_project(ctx.conn, ctx.org_id, pid)  # type: ignore[return-value]


def delete_risk_project(ctx: Ctx, pid: str) -> dict:
    cur = get_risk_project(ctx.conn, ctx.org_id, pid)
    if not cur:
        raise HTTPException(404, "Project not found")
    used = ctx.conn.execute(
        """SELECT (SELECT count(*) FROM scenarios WHERE project_id = %s) AS scenarios,
                  (SELECT count(*) FROM controls WHERE project_id = %s) AS controls""",
        (as_uuid(pid), as_uuid(pid))).fetchone()
    if used["scenarios"] or used["controls"]:
        raise HTTPException(409, f"This project still holds {used['scenarios']} scenario(s) and {used['controls']} control(s). "
                                 "Delete them first, or keep the project.")
    ctx.conn.execute("DELETE FROM risk_projects WHERE id = %s AND org_id = %s", (as_uuid(pid), ctx.org_id))
    audit(ctx, "risk_project_deleted", {"project_id": pid, "name": cur["name"], "year": cur["year"]})
    return {"status": "deleted"}


# ---- scenarios ------------------------------------------------------------------------------------------------------
def _link_dict(r: dict) -> dict:
    default = {"tef": f(r["d_tef"]), "vuln": f(r["d_vuln"]), "lm": f(r["d_lm"])}
    over = {"tef": f(r["tef_red"]), "vuln": f(r["vuln_red"]), "lm": f(r["lm_red"])}
    return {"control_id": str(r["control_id"]), "code": r["code"], "name": r["name"], "status": r["status"], "archived": r["archived"],
            "coverage": f(r["coverage"]), "note": r["note"], "tef_red": over["tef"], "vuln_red": over["vuln"], "lm_red": over["lm"],
            "origin": r.get("origin") or "analyst",
            "default": default, "effective": {k: (over[k] if over[k] is not None else default[k]) for k in default}}


def detail(conn: psycopg.Connection, org_id: str, sid: str, version: int | None = None) -> dict | None:
    s = conn.execute("""SELECT s.*, u.name AS created_by_name FROM scenarios s LEFT JOIN users u ON u.id = s.created_by
                        WHERE s.id = %s AND s.org_id = %s""", (as_uuid(sid), org_id)).fetchone()
    if not s:
        return None
    v = version or s["current_version"]
    inp = conn.execute("SELECT factor, min_v, likely_v, max_v, origin, confidence FROM scenario_inputs WHERE scenario_id = %s AND version = %s",
                       (sid, v)).fetchall()
    inputs = {r["factor"]: [f(r["min_v"]), f(r["likely_v"]), f(r["max_v"])] for r in inp}
    origins = {r["factor"]: (r["origin"] or "analyst") for r in inp}
    confidences = {r["factor"]: r["confidence"] for r in inp}
    links = conn.execute(
        """SELECT sc.control_id, sc.tef_red, sc.vuln_red, sc.lm_red, sc.note, sc.origin, c.code, c.name, c.status, c.coverage, c.archived,
                  c.tef_red AS d_tef, c.vuln_red AS d_vuln, c.lm_red AS d_lm
           FROM scenario_controls sc JOIN controls c ON c.id = sc.control_id WHERE sc.scenario_id = %s AND sc.version = %s ORDER BY c.code""",
        (sid, v)).fetchall()
    sources: dict[str, list[dict]] = {}
    for e in conn.execute(
            """SELECT l.control_id, e.id, e.title, e.url FROM scenario_control_evidence l JOIN evidence e ON e.id = l.evidence_id
               WHERE l.scenario_id = %s AND l.org_id = %s ORDER BY e.title""", (sid, org_id)).fetchall():
        sources.setdefault(str(e["control_id"]), []).append({"id": str(e["id"]), "title": e["title"], "url": e["url"]})
    controls = [{**_link_dict(r), "evidence": sources.get(str(r["control_id"]), [])} for r in links]
    return {"id": str(s["id"]), "project_id": str(s["project_id"]), "code": s["code"], "name": s["name"],
            "description": s["description"], "status": s["status"],
            "archived": s["archived_at"] is not None, "version": v, "current_version": s["current_version"],
            "created_by": s["created_by_name"] or "", "created_at": s["created_at"].isoformat(), "updated_at": s["updated_at"].isoformat(),
            **inputs, "origin": origins, "confidences": confidences, "controls": controls}


def list_scenarios(conn: psycopg.Connection, org_id: str, include_archived: bool, project_id: str | None = None) -> list[dict]:
    """The scenarios of one project's register, or of the whole organisation when no project is named."""
    pid = as_uuid(project_id) if project_id else None
    rows = conn.execute(
        """SELECT s.id, s.code, s.name, s.status, s.current_version, s.archived_at, s.updated_at, u.name AS created_by_name,
                  r.version AS run_version, r.created_at AS run_at,
                  (r.result -> 'results' -> 'current' ->> 'mean')::float AS run_residual,
                  (r.result -> 'results' -> 'inherent' ->> 'mean')::float AS run_inherent
           FROM scenarios s LEFT JOIN users u ON u.id = s.created_by
           LEFT JOIN LATERAL (SELECT * FROM simulations sm WHERE sm.scenario_id = s.id ORDER BY sm.created_at DESC LIMIT 1) r ON true
           WHERE s.org_id = %s AND (%s OR s.archived_at IS NULL) AND (%s::uuid IS NULL OR s.project_id = %s::uuid)
           ORDER BY s.code""", (org_id, include_archived, pid, pid)).fetchall()
    return [{"id": str(r["id"]), "code": r["code"], "name": r["name"], "status": r["status"], "version": r["current_version"],
             "archived": r["archived_at"] is not None, "updated_at": r["updated_at"].isoformat(), "created_by": r["created_by_name"] or "",
             "last_run": None if r["run_at"] is None else {"at": r["run_at"].isoformat(), "version": r["run_version"],
                                                          "residual": r["run_residual"], "inherent": r["run_inherent"],
                                                          "stale": r["run_version"] != r["current_version"]}}
            for r in rows]


def _next_code(conn: psycopg.Connection, org_id: str, project_id: str) -> str:
    nums = [int(m.group(1)) for r in conn.execute("SELECT code FROM scenarios WHERE org_id = %s AND project_id = %s",
                                                  (org_id, project_id)).fetchall()
            if (m := re.fullmatch(r"SCN-(\\d+)", r["code"]))]
    return f"SCN-{max(nums, default=0) + 1:02d}"


def _validate(p: dict) -> None:
    try:
        simcore.to_engine({"id": "x", "name": "x", **{k: p[k] for k in FACTORS}, "controls": []})
    except ValueError as e:
        raise HTTPException(422, str(e))


def _norm(d: dict) -> tuple:
    ins = tuple(tuple(d[k]) for k in FACTORS)
    links = tuple(sorted((c["control_id"], c["tef_red"], c["vuln_red"], c["lm_red"], c["note"]) for c in d["controls"]))
    return ins, links


def _check_links(ctx: Ctx, links: list[dict], current: dict | None, project_id: str) -> None:
    ids = [as_uuid(l["control_id"]) for l in links]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "A control can only be added once")
    if not ids:
        return
    rows = {str(r["id"]): r for r in ctx.conn.execute(
        "SELECT id, archived FROM controls WHERE org_id = %s AND project_id = %s AND id = ANY(%s::uuid[])",
        (ctx.org_id, project_id, ids)).fetchall()}
    already = {c["control_id"] for c in (current or {}).get("controls", [])}
    for i in ids:
        if i not in rows:
            raise HTTPException(422, "One of the controls is not in this project's control library")
        if rows[i]["archived"] and i not in already:
            raise HTTPException(422, "An archived control cannot be added to a scenario")


def _write_version(ctx: Ctx, sid: str, version: int, p: dict, origin: str = "analyst", confidence: str | None = None,
                   previous: dict | None = None, link_origins: dict[str, str] | None = None) -> None:
    """Write one version of the inputs. A factor whose range did not change keeps its old origin and confidence,
    so accepting an AI value for one factor does not relabel the other three."""
    for k in FACTORS:
        lo, mid, hi = p[k]
        o, c = origin, confidence
        old = (previous or {}).get(k)
        if old and [f(x) for x in old["value"]] == [lo, mid, hi]:
            o, c = old["origin"] or "analyst", old["confidence"]
        ctx.conn.execute("""INSERT INTO scenario_inputs (org_id, scenario_id, version, factor, min_v, likely_v, max_v, origin, confidence)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""", (ctx.org_id, sid, version, k, lo, mid, hi, o, c))
    old_links = (previous or {}).get("_links", {})
    for l in p["controls"]:
        cid = as_uuid(l["control_id"])
        o = (link_origins or {}).get(cid) or (link_origins or {}).get(l["control_id"])
        if o is None:
            old = old_links.get(cid)
            same = old and [old[k] for k in ("tef_red", "vuln_red", "lm_red")] == [l["tef_red"], l["vuln_red"], l["lm_red"]]
            o = (old.get("origin") or "analyst") if same else "analyst"
        ctx.conn.execute("""INSERT INTO scenario_controls (org_id, scenario_id, version, control_id, tef_red, vuln_red, lm_red, note, origin)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                         (ctx.org_id, sid, version, cid, l["tef_red"], l["vuln_red"], l["lm_red"], l["note"], o))


def save_scenario(ctx: Ctx, p: dict, sid: str | None, origin: str = "analyst", confidence: str | None = None,
                  link_origins: dict[str, str] | None = None) -> dict:
    """Save a scenario. origin and link_origins say where the values came from: analyst, or ai_accepted after a person approved."""
    _validate(p)
    if sid is None:
        pid = project_or_default(ctx.conn, ctx.org_id, p.get("project_id"))
        _check_links(ctx, p["controls"], None, pid)
        code = (p.get("code") or "").strip() or _next_code(ctx.conn, ctx.org_id, pid)  # type: ignore[arg-type]
        try:
            row = ctx.conn.execute("""INSERT INTO scenarios (org_id, project_id, code, name, description, status, created_by, current_version)
                                      VALUES (%s, %s, %s, %s, %s, 'draft', %s, 1) RETURNING id""",
                                   (ctx.org_id, pid, code, p["name"], p["description"], ctx.user_id)).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, f"A scenario with code {code} already exists in this project")
        sid = str(row["id"])
        _write_version(ctx, sid, 1, p, origin, confidence, link_origins=link_origins)
        audit(ctx, "scenario_created", {"scenario_id": sid, "project_id": pid, "code": code})
        return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]

    cur = ctx.conn.execute("SELECT current_version, archived_at, project_id FROM scenarios WHERE id = %s AND org_id = %s FOR UPDATE",
                           (as_uuid(sid), ctx.org_id)).fetchone()
    if not cur:
        raise HTTPException(404, "Scenario not found")
    if cur["archived_at"]:
        raise HTTPException(409, "An archived scenario cannot be edited. Restore it first.")
    if p.get("version") != cur["current_version"]:
        raise HTTPException(409, "Someone else changed this scenario since you opened it. Reload it to see their changes.")
    existing = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    _check_links(ctx, p["controls"], existing, str(cur["project_id"]))
    changed = _norm(existing) != _norm(p)  # type: ignore[arg-type]
    version = cur["current_version"] + (1 if changed else 0)
    if changed:
        prev = {k: {"value": existing[k], "origin": existing["origin"].get(k), "confidence": existing["confidence"].get(k)}
                for k in FACTORS}  # type: ignore[index]
        prev["_links"] = {c["control_id"]: {"tef_red": c["tef_red"], "vuln_red": c["vuln_red"], "lm_red": c["lm_red"],
                                              "origin": c.get("origin") or "analyst"} for c in existing["controls"]}  # type: ignore[index]
        _write_version(ctx, sid, version, p, origin, confidence, prev, link_origins)
    ctx.conn.execute("UPDATE scenarios SET name = %s, description = %s, current_version = %s, updated_at = now() WHERE id = %s",
                     (p["name"], p["description"], version, sid))
    audit(ctx, "scenario_updated", {"scenario_id": sid, "code": existing["code"], "version": version, "new_version": changed})  # type: ignore[index]
    return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]


def duplicate_scenario(ctx: Ctx, sid: str) -> dict:
    src = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not src:
        raise HTTPException(404, "Scenario not found")
    payload = {"project_id": src["project_id"], "name": f"{src['name']} (copy)"[:200], "description": src["description"],
               **{k: src[k] for k in FACTORS},
               "controls": [{k: c[k] for k in ("control_id", "tef_red", "vuln_red", "lm_red", "note")} for c in src["controls"]]}
    return save_scenario(ctx, payload, None)


def set_archived(ctx: Ctx, sid: str, archived: bool) -> dict:
    cur = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not cur:
        raise HTTPException(404, "Scenario not found")
    ctx.conn.execute("UPDATE scenarios SET archived_at = CASE WHEN %s THEN now() ELSE NULL END, updated_at = now() WHERE id = %s", (archived, sid))
    audit(ctx, "scenario_archived" if archived else "scenario_restored", {"scenario_id": sid, "code": cur["code"]})
    return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]


# ---- running -------------------------------------------------------------------------------------------------------
def engine_dict(d: dict, st: dict) -> dict:
    """The exact simulation input for a scenario version: ranges, plus each control's effective effect and status."""
    controls = []
    for c in d["controls"]:
        partial = c["status"] == "partial"
        controls.append({"id": c["code"], "name": c["name"], "tef_red": c["effective"]["tef"], "vuln_red": c["effective"]["vuln"],
                         "lm_red": c["effective"]["lm"], "implemented": c["status"] != "not_implemented",
                         "coverage": (c["coverage"] if c["coverage"] is not None else st["partial_coverage"]) if partial else 1.0})
    return {"id": d["code"], "name": d["name"], **{k: d[k] for k in FACTORS}, "controls": controls}


def run_scenario(ctx: Ctx, sid: str, n: int | None, seed: int | None, dist: str | None, appetite: float | None) -> dict:
    d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    if d["archived"]:
        raise HTTPException(409, "An archived scenario cannot be run. Restore it first.")
    st = get_settings(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
    n, dist, appetite = n or int(st["iterations"]), dist or st["distribution"], appetite if appetite is not None else st["appetite_annual"]
    eng = engine_dict(d, st)
    result = simcore.run(eng, n, seed, dist, appetite)
    row = ctx.conn.execute(
        """INSERT INTO simulations (org_id, scenario_id, version, n, seed, distribution, engine_version, request, result, run_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, created_at""",
        (ctx.org_id, sid, d["version"], n, result["seed"], dist, result["engine_version"],
         Jsonb({"scenario": eng, "n": n, "seed": result["seed"], "dist": dist, "appetite": appetite}), Jsonb(result), ctx.user_id)).fetchone()
    audit(ctx, "scenario_run", {"scenario_id": sid, "code": d["code"], "version": d["version"], "run_id": str(row["id"]), "seed": result["seed"]})
    return {**result, "run_id": str(row["id"]), "created_at": row["created_at"].isoformat(),
            "scenario": {"id": sid, "code": d["code"], "name": d["name"], "version": d["version"]}}


def submit_scenario(ctx: Ctx, sid: str) -> dict:
    """An analyst sends a scenario to a reviewer. The version is frozen for the reviewer to see."""
    cur = ctx.conn.execute("SELECT status, archived_at, current_version FROM scenarios WHERE id = %s AND org_id = %s FOR UPDATE",
                           (as_uuid(sid), ctx.org_id)).fetchone()
    if not cur:
        raise HTTPException(404, "Scenario not found")
    if cur["archived_at"]:
        raise HTTPException(409, "An archived scenario cannot be sent for review.")
    unreviewed = ctx.conn.execute(
        "SELECT count(*) AS n FROM scenario_inputs WHERE scenario_id = %s AND version = %s AND origin = 'ai_unreviewed'",
        (as_uuid(sid), cur["current_version"])).fetchone()["n"]
    if unreviewed:
        raise HTTPException(409, "Review the AI values before you submit. Open the Review step to see what needs fixing.")
    if cur["status"] == "in_review":
        raise HTTPException(409, "This scenario is already waiting for review.")
    ctx.conn.execute("UPDATE scenarios SET status = 'in_review', updated_at = now() WHERE id = %s", (sid,))
    audit(ctx, "scenario_submitted", {"scenario_id": sid})
    return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]


def review_scenario(ctx: Ctx, sid: str, decision: str, comment: str) -> dict:
    """A reviewer approves, asks for changes, or rejects the scenario's current version."""
    cur = ctx.conn.execute("SELECT created_by, status, archived_at, current_version FROM scenarios WHERE id = %s AND org_id = %s FOR UPDATE",
                           (as_uuid(sid), ctx.org_id)).fetchone()
    if not cur:
        raise HTTPException(404, "Scenario not found")
    if cur["archived_at"]:
        raise HTTPException(409, "An archived scenario cannot be reviewed.")
    if cur["status"] == "draft":
        raise HTTPException(409, "Send the scenario for review before you decide on it.")
    if cur["created_by"] and str(cur["created_by"]) == ctx.user_id:
        raise HTTPException(409, "You cannot review a scenario that you created.")
    st = get_settings(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
    ctx.conn.execute(
        """INSERT INTO reviews (org_id, scenario_id, version, submitted_by, reviewer_id, decision, comment, decided_at, valid_until)
           VALUES (%s, %s, %s, %s, %s, %s, %s, now(), CASE WHEN %s = 'approved'
                   THEN (now() + (%s || ' months')::interval)::date ELSE NULL END)""",
        (ctx.org_id, sid, cur["current_version"], cur["created_by"], ctx.user_id, decision, comment,
         decision, int(st["approval_valid_months"])))
    ctx.conn.execute("UPDATE scenarios SET status = %s, updated_at = now() WHERE id = %s", (decision, sid))
    audit(ctx, "scenario_reviewed", {"scenario_id": sid, "decision": decision, "version": cur["current_version"],
                                     "comment": comment})
    return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]


# ---- evidence library -----------------------------------------------------------------------------------------------
def list_evidence(conn: psycopg.Connection, org_id: str) -> list[dict]:
    rows = conn.execute(
        """SELECT e.id, e.title, e.type, e.publisher, e.year, e.url, e.reliability, e.added_at, u.name AS added_by_name
           FROM evidence e LEFT JOIN users u ON u.id = e.added_by WHERE e.org_id = %s ORDER BY e.added_at DESC""", (org_id,)).fetchall()
    return [{"id": str(r["id"]), "title": r["title"], "type": r["type"], "publisher": r["publisher"], "year": r["year"],
             "url": r["url"], "reliability": r["reliability"], "added_at": r["added_at"].isoformat(),
             "added_by": r["added_by_name"] or ""} for r in rows]


def list_runs(conn: psycopg.Connection, org_id: str, sid: str) -> list[dict]:
    rows = conn.execute(
        """SELECT sm.id, sm.version, sm.n, sm.seed, sm.distribution, sm.created_at, u.name AS who, u.email,
                  sm.result -> 'results' -> 'current' AS cur, sm.result -> 'results' -> 'inherent' AS inh
           FROM simulations sm LEFT JOIN users u ON u.id = sm.run_by WHERE sm.scenario_id = %s AND sm.org_id = %s
           ORDER BY sm.created_at DESC LIMIT 50""", (as_uuid(sid), org_id)).fetchall()
    return [{"run_id": str(r["id"]), "version": r["version"], "n": r["n"], "seed": r["seed"], "distribution": r["distribution"],
             "created_at": r["created_at"].isoformat(), "run_by": r["who"] or r["email"] or "", "current": r["cur"], "inherent": r["inh"]}
            for r in rows]


def get_run(conn: psycopg.Connection, org_id: str, sid: str, run_id: str) -> dict | None:
    r = conn.execute("""SELECT sm.*, s.code, s.name FROM simulations sm JOIN scenarios s ON s.id = sm.scenario_id
                        WHERE sm.id = %s AND sm.scenario_id = %s AND sm.org_id = %s""", (as_uuid(run_id), as_uuid(sid), org_id)).fetchone()
    if not r:
        return None
    return {**r["result"], "run_id": str(r["id"]), "created_at": r["created_at"].isoformat(), "request": r["request"],
            "scenario": {"id": sid, "code": r["code"], "name": r["name"], "version": r["version"]}}


# ---- dashboard ------------------------------------------------------------------------------------------------------
def _seed(sid: str, version: int) -> int:
    """Each scenario gets its own random stream, so scenarios are independent when added together."""
    return int(hashlib.sha256(f"{sid}:{version}".encode()).hexdigest()[:8], 16) % 2**31


def dashboard(conn: psycopg.Connection, org_id: str, include_drafts: bool | None, project_id: str | None = None) -> dict:
    """The numbers for one project, or for every project when none is named."""
    st = get_settings(conn, org_id)
    inc = st["include_drafts"] if include_drafts is None else include_drafts
    pid = as_uuid(project_id) if project_id else None
    ids = [str(r["id"]) for r in conn.execute(
        """SELECT id FROM scenarios WHERE org_id = %s AND archived_at IS NULL AND (%s OR status = 'approved')
             AND (%s::uuid IS NULL OR project_id = %s::uuid) ORDER BY code""", (org_id, inc, pid, pid)).fetchall()]
    excluded = conn.execute(
        """SELECT count(*) AS n FROM scenarios WHERE org_id = %s AND archived_at IS NULL AND status <> 'approved'
             AND (%s::uuid IS NULL OR project_id = %s::uuid)""", (org_id, pid, pid)).fetchone()["n"] if not inc else 0
    n, dist = int(st["iterations"]), st["distribution"]
    per, cur_sum, inh_sum = [], None, None
    for sid in ids:
        d = detail(conn, org_id, sid)
        assert d is not None
        L = simcore.losses(engine_dict(d, st), n, _seed(sid, d["version"]), dist)
        cur, inh = Result(L["current"]), Result(L["inherent"])
        level, note = controls_level_label(d["controls"])
        per.append({"id": sid, "code": d["code"], "name": d["name"], "status": d["status"], "version": d["version"],
                    "inherent": inh.mean, "residual": cur.mean, "effectiveness": (1 - cur.mean / inh.mean) if inh.mean else 0.0,
                    "p90": cur.p90, "p95": cur.p95, "level": level_for(cur.mean, st),
                    "controls_level": level, "controls_note": note})
        cur_sum = L["current"] if cur_sum is None else cur_sum + L["current"]
        inh_sum = L["inherent"] if inh_sum is None else inh_sum + L["inherent"]
    per.sort(key=lambda x: -x["residual"])
    portfolio = None
    if cur_sum is not None:
        tot, inh_tot = Result(cur_sum), Result(inh_sum)  # type: ignore[arg-type]
        ap = st["appetite_annual"]
        portfolio = {"count": len(per), "residual": tot.mean, "inherent": inh_tot.mean, "p90": tot.p90, "p95": tot.p95,
                     "effectiveness": (1 - tot.mean / inh_tot.mean) if inh_tot.mean else 0.0, "appetite": ap,
                     "appetite_status": "within" if tot.mean <= ap else "exceeds", "appetite_remaining": ap - tot.mean,
                     "prob_exceed_appetite": tot.prob_exceed(ap), "exceedance": tot.exceedance_curve(40),
                     "sum_of_p90": sum(x["p90"] for x in per)}
    drafts = conn.execute(
        """SELECT count(*) AS n FROM scenarios WHERE org_id = %s AND archived_at IS NULL AND status = 'draft'
             AND (%s::uuid IS NULL OR project_id = %s::uuid)""", (org_id, pid, pid)).fetchone()["n"]
    accepted = conn.execute(
        """SELECT count(*) AS n FROM scenario_inputs i JOIN scenarios s ON s.id = i.scenario_id
           WHERE i.org_id = %s AND i.origin IN ('ai_accepted', 'ai_unreviewed') AND i.version = s.current_version
             AND s.archived_at IS NULL AND (%s::uuid IS NULL OR s.project_id = %s::uuid)""", (org_id, pid, pid)).fetchone()["n"]
    gaps = conn.execute(
        """SELECT count(*) AS n FROM controls WHERE org_id = %s AND NOT archived AND status <> 'implemented'
             AND (%s::uuid IS NULL OR project_id = %s::uuid)""", (org_id, pid, pid)).fetchone()["n"]
    steps = []
    if drafts:
        steps.append({"kind": "drafts", "count": int(drafts),
                      "text": f"{drafts} draft scenario{' ' if drafts == 1 else 's'} not approved. Send {'it' if drafts == 1 else 'them'} for review."})
    if accepted:
        steps.append({"kind": "ai_values", "count": int(accepted),
                      "text": f"{accepted} risk value{' ' if accepted == 1 else 's'} came from the AI. Review {'it' if accepted == 1 else 'them'} and check the sources."})
    if gaps:
        steps.append({"kind": "controls", "count": int(gaps),
                      "text": f"{gaps} control{' ' if gaps == 1 else 's'} not in place. Set the status in the control library."})
    return {"settings": st, "include_drafts": inc, "excluded": int(excluded), "n": n, "distribution": dist, "scenarios": per,
            "portfolio": portfolio, "next_steps": steps}


# ---- AI-proposed changes -------------------------------------------------------------------------------------------
# The AI never writes data. It proposes a change here; a person with the analyst or admin role approves or rejects it.
CHANGE_TOOLS = ("fair.propose_value", "evidence.propose_add", "control.propose_add", "control.propose_change")
EVIDENCE_TYPES = ("public_report", "regulator", "standard", "your_data", "expert_estimate")
RELIABILITY = ("high", "medium", "low")


def _reason_of(args: dict) -> str:
    return str(args.get("reason", "")).strip()[:500]


def _change_dict(r: dict, codes: dict[str, str]) -> dict:
    args = r["args"] if isinstance(r["args"], dict) else {}
    sid = str(args.get("scenario_id", ""))
    return {"id": r["id"], "tool": r["tool"], "status": r["status"], "args": args, "reason": r["reason"] or "",
            "scenario_code": codes.get(sid, ""), "result": r["result"],
            "proposed_by": r["proposed_by_name"] or r["proposed_by_email"] or "",
            "created_at": r["created_at"].isoformat(),
            "decided_by": (r["decided_by_name"] or r["decided_by_email"] or None) if r["decided_at"] else None,
            "decided_at": r["decided_at"].isoformat() if r["decided_at"] else None}


def list_ai_changes(conn: psycopg.Connection, org_id: str, status: str | None = None, ids: list[int] | None = None) -> list[dict]:
    rows = conn.execute(
        """SELECT c.id, c.tool, c.args, c.status, c.reason, c.result, c.created_at, c.decided_at,
                  p.name AS proposed_by_name, p.email AS proposed_by_email, d.name AS decided_by_name, d.email AS decided_by_email
           FROM ai_changes c LEFT JOIN users p ON p.id = c.proposed_by LEFT JOIN users d ON d.id = c.decided_by
           WHERE c.org_id = %s AND (%s::text IS NULL OR c.status = %s) AND (%s::bigint[] IS NULL OR c.id = ANY(%s::bigint[]))
           ORDER BY c.created_at DESC, c.id DESC LIMIT 200""", (org_id, status, status, ids, ids)).fetchall()
    wanted = set()
    for r in rows:
        args = r["args"] if isinstance(r["args"], dict) else {}
        try:
            wanted.add(as_uuid(str(args.get("scenario_id", ""))))
        except HTTPException:
            pass  # a proposal that names no real scenario still shows, with an empty code
    codes = {str(x["id"]): x["code"] for x in conn.execute(
        "SELECT id, code FROM scenarios WHERE org_id = %s AND id = ANY(%s::uuid[])", (org_id, list(wanted))).fetchall()} if wanted else {}
    return [_change_dict(r, codes) for r in rows]


def propose_changes(ctx: Ctx, items: list[dict]) -> list[dict]:
    """Keep the changes the AI proposed. Nothing is applied here: each one waits for a person."""
    if not items:
        return []
    ids: list[int] = []
    for it in items:
        tool = str(it.get("tool", ""))
        if tool not in CHANGE_TOOLS:
            continue  # an unknown tool is never stored
        args = it.get("args") if isinstance(it.get("args"), dict) else {}
        row = ctx.conn.execute("INSERT INTO ai_changes (org_id, tool, args, proposed_by, reason) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                               (ctx.org_id, tool, Jsonb(args), ctx.user_id, _reason_of(args))).fetchone()
        ids.append(row["id"])
    if ids:
        audit(ctx, "ai_changes_proposed", {"ids": ids, "count": len(ids)})
    return list_ai_changes(ctx.conn, ctx.org_id, None, ids) if ids else []


def _numbers3(value: Any) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise HTTPException(422, "The proposed value needs three numbers: min, likely, max.")
    try:
        return [float(x) for x in value]
    except (TypeError, ValueError):
        raise HTTPException(422, "The proposed value needs three numbers: min, likely, max.")


def _apply_input_change(ctx: Ctx, args: dict) -> dict:
    factor = str(args.get("factor", "")).strip().lower()
    if factor not in FACTORS:
        raise HTTPException(422, "The proposal does not name an input. Use tef, vuln, primary or secondary.")
    value = _numbers3(args.get("value"))
    sid = str(args.get("scenario_id", ""))
    d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(422, "The scenario in this proposal no longer exists.")
    if d["archived"]:
        raise HTTPException(409, "An archived scenario cannot be changed. Restore it first.")
    confidence = str(args.get("confidence", "")).strip().lower() or None
    payload = {"name": d["name"], "description": d["description"], "version": d["current_version"],
               **{k: d[k] for k in FACTORS},
               "controls": [{k: c[k] for k in ("control_id", "tef_red", "vuln_red", "lm_red", "note")} for c in d["controls"]]}
    payload[factor] = value
    conf = confidence if confidence in ("high", "medium", "low") else None
    new = save_scenario(ctx, payload, sid, origin="ai_accepted", confidence=conf)
    # If the suggested range equals the value already there, save_scenario makes no new version. The person still
    # accepted an AI value, so the origin must change on the current version. This keeps the history honest.
    row = ctx.conn.execute("SELECT origin, confidence FROM scenario_inputs WHERE scenario_id = %s AND version = %s AND factor = %s",
                           (sid, new["version"], factor)).fetchone()
    if row and (row["origin"] != "ai_accepted" or row["confidence"] != conf):
        ctx.conn.execute("""UPDATE scenario_inputs SET origin = 'ai_accepted', confidence = %s
                            WHERE scenario_id = %s AND version = %s AND factor = %s""",
                         (conf, sid, new["version"], factor))
        audit(ctx, "input_origin_changed", {"scenario_id": sid, "code": new["code"], "factor": factor,
                                            "version": new["version"], "from": row["origin"], "to": "ai_accepted"})
    return {"scenario_id": sid, "code": new["code"], "version": new["version"], "factor": factor, "value": value}


def _apply_evidence_add(ctx: Ctx, args: dict) -> dict:
    title = str(args.get("title", "")).strip()[:300]
    if not title:
        raise HTTPException(422, "The proposed source needs a title.")
    source_type = str(args.get("source_type", "")).strip() or None
    if source_type and source_type not in EVIDENCE_TYPES:
        raise HTTPException(422, "The source type must be one of " + ", ".join(EVIDENCE_TYPES) + ".")
    reliability = str(args.get("reliability", "")).strip().lower() or None
    if reliability and reliability not in RELIABILITY:
        reliability = None
    url = str(args.get("url", "")).strip()[:2000] or None
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(422, "The link must start with http or https.")
    year: int | None = None
    try:
        if args.get("year") not in (None, ""):
            year = int(args["year"])
    except (TypeError, ValueError):
        year = None
    if year is not None and not 1900 <= year <= 2100:
        year = None
    row = ctx.conn.execute(
        """INSERT INTO evidence (org_id, title, type, publisher, year, url, reliability, added_by)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (ctx.org_id, title, source_type, str(args.get("publisher", "")).strip()[:200] or None, year, url, reliability,
         ctx.user_id)).fetchone()
    return {"evidence_id": str(row["id"]), "title": title, "url": url}


def _fraction(args: dict, key: str, default: float = 0.0) -> float:
    try:
        return min(max(float(args.get(key, default) or 0), 0.0), 1.0)
    except (TypeError, ValueError):
        raise HTTPException(422, f"The proposed value for {key} must be a number between 0 and 1.")


def _apply_control_add(ctx: Ctx, args: dict) -> dict:
    """Add one control from the AI's proposal. The new control starts as not implemented."""
    code = str(args.get("code", "")).strip()[:40]
    name = str(args.get("name", "")).strip()[:200]
    if not code or not name:
        raise HTTPException(422, "The proposed control needs a code and a name.")
    out = create_control(ctx, {"code": code, "name": name,
                               "description": str(args.get("description", "")).strip()[:1000],
                               "status": "not_implemented", "tef_red": _fraction(args, "tef_red"),
                               "vuln_red": _fraction(args, "vuln_red"), "lm_red": _fraction(args, "lm_red"),
                               "coverage": None, "cost": None})
    return {"control_id": out["id"], "code": out["code"], "name": out["name"]}


def _apply_control_change(ctx: Ctx, args: dict) -> dict:
    """Change the effect of one control that already exists in the library."""
    cid = str(args.get("control_id", "")).strip()
    cur = get_control(ctx.conn, ctx.org_id, cid)  # type: ignore[arg-type]
    if not cur:
        raise HTTPException(422, "The control in this proposal no longer exists.")
    patch = {k: _fraction(args, k) for k in ("tef_red", "vuln_red", "lm_red") if k in args}
    if not patch:
        raise HTTPException(422, "The proposal names no new effect.")
    out = update_control(ctx, cid, patch)
    return {"control_id": cid, "code": out["code"], "name": out["name"],
            "tef_red": out["tef_red"], "vuln_red": out["vuln_red"], "lm_red": out["lm_red"]}


def decide_ai_change(ctx: Ctx, change_id: int, approve: bool) -> dict:
    """A person approves or rejects one proposal. An approved change is applied here, once."""
    row = ctx.conn.execute("SELECT id, tool, args, status FROM ai_changes WHERE id = %s AND org_id = %s FOR UPDATE",
                           (change_id, ctx.org_id)).fetchone()
    if not row:
        raise HTTPException(404, "Proposal not found")
    if row["status"] != "pending":
        raise HTTPException(409, f"This proposal was already {row['status']}.")
    args = row["args"] if isinstance(row["args"], dict) else {}
    result = None
    if approve:
        if row["tool"] == "fair.propose_value":
            result = _apply_input_change(ctx, args)
        elif row["tool"] == "evidence.propose_add":
            result = _apply_evidence_add(ctx, args)
        elif row["tool"] == "control.propose_add":
            result = _apply_control_add(ctx, args)
        elif row["tool"] == "control.propose_change":
            result = _apply_control_change(ctx, args)
        else:
            raise HTTPException(422, "This proposal uses a tool this app cannot apply. Reject it.")
    ctx.conn.execute("""UPDATE ai_changes SET status = %s, decided_by = %s, decided_at = now(), result = %s
                        WHERE id = %s AND org_id = %s""",
                     ("approved" if approve else "rejected", ctx.user_id,
                      Jsonb(result) if result is not None else None, change_id, ctx.org_id))
    audit(ctx, "ai_change_approved" if approve else "ai_change_rejected",
          {"change_id": change_id, "tool": row["tool"], "result": result})
    out = list_ai_changes(ctx.conn, ctx.org_id, None, [change_id])
    return out[0] if out else {"id": change_id}


# ---- AI input suggestions --------------------------------------------------------------------------------------------
# The AI suggests a range for each factor. Each row keeps its confidence, its sources, its gap and its method, so the
# page can show the basis before a person accepts anything. Accepting applies the value; rejecting changes nothing.
def _suggestion_dict(r: dict) -> dict:
    return {"id": r["id"], "scenario_id": str(r["scenario_id"]), "version": r["version"], "factor": r["factor"],
            "min": f(r["min_v"]), "likely": f(r["likely_v"]), "max": f(r["max_v"]),
            "confidence": r["confidence"], "sources": r["sources"] if isinstance(r["sources"], list) else [],
            "gap": r["gap"], "method": r["method"], "status": r["status"], "change_id": r["change_id"],
            "created_at": r["created_at"].isoformat(),
            "decided_at": r["decided_at"].isoformat() if r["decided_at"] else None,
            "decided_by": r["decided_by_name"] or ""}


def list_suggestions(conn: psycopg.Connection, org_id: str, sid: str) -> list[dict]:
    """The newest suggestion for each factor, in the order the inputs appear on the page."""
    rows = conn.execute(
        """SELECT DISTINCT ON (s.factor) s.*, u.name AS decided_by_name
           FROM ai_suggestions s LEFT JOIN users u ON u.id = s.decided_by
           WHERE s.scenario_id = %s AND s.org_id = %s AND s.status <> 'superseded'
           ORDER BY s.factor, s.created_at DESC, s.id DESC""", (as_uuid(sid), org_id)).fetchall()
    order = {k: i for i, k in enumerate(FACTORS)}
    return [_suggestion_dict(r) for r in sorted(rows, key=lambda r: order.get(r["factor"], 99))]


def save_suggestions(ctx: Ctx, sid: str, items: list[dict]) -> list[dict]:
    """Replace the pending suggestions for one scenario with a fresh set. Nothing is applied here."""
    d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    by_factor: dict[str, dict] = {}
    for it in items:
        if it.get("factor") in FACTORS:
            by_factor[str(it["factor"])] = it  # one pending row per factor
    ctx.conn.execute("UPDATE ai_suggestions SET status = 'superseded' WHERE scenario_id = %s AND org_id = %s AND status = 'pending'",
                     (as_uuid(sid), ctx.org_id))
    ids: list[int] = []
    for factor, it in by_factor.items():
        row = ctx.conn.execute(
            """INSERT INTO ai_suggestions (org_id, scenario_id, version, factor, min_v, likely_v, max_v, confidence,
                                           sources, gap, method, change_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (ctx.org_id, as_uuid(sid), d["current_version"], factor, it["min"], it["likely"], it["max"],
             it.get("confidence") or "low", Jsonb(it.get("sources") or []), it.get("gap") or "none found",
             it.get("method") or "", it.get("change_id"))).fetchone()
        ids.append(row["id"])  # type: ignore[index]
    if ids:
        audit(ctx, "ai_suggestions_saved", {"scenario_id": sid, "factors": sorted(by_factor), "ids": ids})
    return list_suggestions(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]


def decide_suggestion(ctx: Ctx, suggestion_id: int, approve: bool) -> list[dict]:
    """A person accepts or rejects one suggestion. Accepting applies its range with the origin ai_accepted."""
    row = ctx.conn.execute(
        """SELECT id, scenario_id, factor, status, change_id, min_v, likely_v, max_v, confidence
           FROM ai_suggestions WHERE id = %s AND org_id = %s FOR UPDATE""", (suggestion_id, ctx.org_id)).fetchone()
    if not row:
        raise HTTPException(404, "Suggestion not found")
    if row["status"] != "pending":
        raise HTTPException(409, f"This suggestion was already {row['status']}.")
    if approve:
        change = None
        if row["change_id"]:
            change = ctx.conn.execute("SELECT status FROM ai_changes WHERE id = %s AND org_id = %s",
                                      (row["change_id"], ctx.org_id)).fetchone()
        if change and change["status"] == "pending":
            decide_ai_change(ctx, int(row["change_id"]), True)
        else:
            sid = str(row["scenario_id"])
            value = [f(row["min_v"]), f(row["likely_v"]), f(row["max_v"])]
            _apply_input_change(ctx, {"scenario_id": sid, "factor": row["factor"], "value": value,
                                      "confidence": row["confidence"], "reason": "suggestion accepted by a person"})
    ctx.conn.execute("UPDATE ai_suggestions SET status = %s, decided_by = %s, decided_at = now() WHERE id = %s AND org_id = %s",
                     ("accepted" if approve else "rejected", ctx.user_id, suggestion_id, ctx.org_id))
    audit(ctx, "ai_suggestion_accepted" if approve else "ai_suggestion_rejected", {})


# ---- scenario health checks -----------------------------------------------------------------------------------------
def health(conn: psycopg.Connection, org_id: str, sid: str) -> dict | None:
    """What still needs a person's attention before this scenario is fit for the register."""
    d = detail(conn, org_id, sid)
    if not d:
        return None
    checks: list[dict] = []
    unreviewed = conn.execute(
        "SELECT count(*) AS n FROM scenario_inputs WHERE scenario_id = %s AND version = %s AND origin = 'ai_unreviewed'",
        (sid, d["version"])).fetchone()["n"]
    if unreviewed:
        checks.append({"key": "ai_values", "status": "fix",
                       "title": f"{unreviewed} AI value{' needs' if unreviewed == 1 else 's need'} review",
                       "detail": "Open the Review step and accept, change or replace each value the AI filled in.",
                       "action": "review"})
    if d["status"] != "approved":
        checks.append({"key": "approval", "status": "warn", "title": f"The scenario is {d['status'].replace('_', ' ')}",
                       "detail": "Send it for review. Only an approved scenario counts as agreed risk.",
                       "action": "review"})
    if not d["controls"]:
        checks.append({"key": "controls", "status": "warn", "title": "No controls are linked",
                       "detail": "Link the controls that reduce this risk, or record that none is in place.",
                       "action": "controls"})
    else:
        missing = [c["code"] for c in d["controls"] if c["status"] == "not_implemented"]
        if missing:
            checks.append({"key": "not_implemented", "status": "warn",
                           "title": f"{len(missing)} control{' is' if len(missing) == 1 else 's are'} not in place",
                           "detail": "Check the status of " + ", ".join(missing) + " in the control library.",
                           "action": "library"})
        if not any(c.get("evidence") for c in d["controls"]):
            checks.append({"key": "evidence", "status": "warn", "title": "No source is attached to a control",
                           "detail": "Attach at least one source, so another person can check the effect.",
                           "action": "controls"})
    if not checks:
        checks.append({"key": "ready", "status": "ok", "title": "Everything is in place",
                       "detail": "The values are reviewed, an approver agreed, and the controls have sources.",
                       "action": None})
    return {"scenario_id": sid, "version": d["version"], "checks": checks,
            "ready": not any(c["status"] == "fix" for c in checks)}


def accept_ai_value(ctx: Ctx, sid: str, factor: str) -> dict:
    """A person accepts the AI's value for one factor without opening the suggestion card."""
    d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    if factor not in FACTORS:
        raise HTTPException(422, "Use tef, vuln, primary or secondary.")
    row = ctx.conn.execute(
        """SELECT id FROM ai_suggestions WHERE scenario_id = %s AND org_id = %s AND factor = %s AND status = 'pending'
           ORDER BY created_at DESC, id DESC LIMIT 1""", (sid, ctx.org_id, factor)).fetchone()
    if row:
        decide_suggestion(ctx, int(row["id"]), True)
        return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]
    cur = ctx.conn.execute(
        "SELECT origin FROM scenario_inputs WHERE scenario_id = %s AND version = %s AND factor = %s",
        (sid, d["version"], factor)).fetchone()
    if not cur:
        raise HTTPException(404, "That input is not saved yet.")
    if cur["origin"] != "ai_unreviewed":
        raise HTTPException(409, "This value is not waiting for review.")
    ctx.conn.execute("""UPDATE scenario_inputs SET origin = 'ai_accepted'
                        WHERE scenario_id = %s AND version = %s AND factor = %s""", (sid, d["version"], factor))
    audit(ctx, "input_origin_changed", {"scenario_id": sid, "code": d["code"], "factor": factor,
                                        "version": d["version"], "from": "ai_unreviewed", "to": "ai_accepted"})
    return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]


# ---- AI suggestions for the effect of one linked control -----------------------------------------------------------
def _effect_suggestion(r: dict) -> dict:
    return {"id": r["id"], "control_id": str(r["control_id"]), "tef": f(r["tef_red"]), "vuln": f(r["vuln_red"]),
            "lm": f(r["lm_red"]), "confidence": r["confidence"],
            "sources": r["sources"] if isinstance(r["sources"], list) else [],
            "gap": r["gap"], "method": r["method"], "status": r["status"], "created_at": r["created_at"].isoformat(),
            "decided_at": r["decided_at"].isoformat() if r["decided_at"] else None,
            "decided_by": r["decided_by_name"] or ""}


def list_control_effects(conn: psycopg.Connection, org_id: str, sid: str) -> list[dict] | None:
    """Every linked control with its newest effect suggestion, for the effects step."""
    d = detail(conn, org_id, sid)
    if not d:
        return None
    rows = conn.execute(
        """SELECT DISTINCT ON (cs.control_id) cs.*, u.name AS decided_by_name
           FROM control_suggestions cs LEFT JOIN users u ON u.id = cs.decided_by
           WHERE cs.scenario_id = %s AND cs.org_id = %s AND cs.status <> 'superseded'
           ORDER BY cs.control_id, (cs.status = 'pending') DESC, cs.created_at DESC, cs.id DESC""",
        (as_uuid(sid), org_id)).fetchall()
    by_control = {str(r["control_id"]): _effect_suggestion(r) for r in rows}
    return [{**c, "suggestion": by_control.get(c["control_id"])} for c in d["controls"]]


def save_control_suggestions(ctx: Ctx, sid: str, items: list[dict]) -> list[dict]:
    """Replace the pending effect suggestions for one scenario. Nothing is applied here."""
    d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    linked = {c["control_id"] for c in d["controls"]}
    keep: dict[str, dict] = {}
    for it in items:
        cid = str(it.get("control_id", ""))
        if cid in linked:
            keep[cid] = it
    ctx.conn.execute("UPDATE control_suggestions SET status = 'superseded' WHERE scenario_id = %s AND org_id = %s AND status = 'pending'",
                     (as_uuid(sid), ctx.org_id))
    for cid, it in keep.items():
        ctx.conn.execute(
            """INSERT INTO control_suggestions (org_id, scenario_id, version, control_id, tef_red, vuln_red, lm_red,
                                                confidence, sources, gap, method, change_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (ctx.org_id, as_uuid(sid), d["version"], as_uuid(cid), it["tef"], it["vuln"], it["lm"],
             it.get("confidence") or "low", Jsonb(it.get("sources") or []), it.get("gap") or "none found",
             it.get("method") or "", it.get("change_id")))
    if keep:
        audit(ctx, "ai_control_suggestions_saved", {"scenario_id": sid, "controls": sorted(keep)})
    return list_control_effects(ctx.conn, ctx.org_id, sid) or []  # type: ignore[arg-type]


def decide_control_suggestion(ctx: Ctx, suggestion_id: int, approve: bool) -> list[dict]:
    """A person accepts or rejects the AI's effect for one control link. Accepting rewrites that link only."""
    row = ctx.conn.execute(
        """SELECT id, scenario_id, control_id, status, tef_red, vuln_red, lm_red
           FROM control_suggestions WHERE id = %s AND org_id = %s FOR UPDATE""", (suggestion_id, ctx.org_id)).fetchone()
    if not row:
        raise HTTPException(404, "Suggestion not found")
    if row["status"] != "pending":
        raise HTTPException(409, f"This suggestion was already {row['status']}.")
    sid = str(row["scenario_id"])
    if approve:
        d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
        if not d:
            raise HTTPException(404, "Scenario not found")
        if d["archived"]:
            raise HTTPException(409, "An archived scenario cannot be changed. Restore it first.")
        target = str(row["control_id"])
        if target not in {c["control_id"] for c in d["controls"]}:
            raise HTTPException(422, "That control is no longer linked to this scenario.")
        payload = {"name": d["name"], "description": d["description"], "version": d["current_version"],
                   **{k: d[k] for k in FACTORS},
                   "controls": [{k: c[k] for k in ("control_id", "tef_red", "vuln_red", "lm_red", "note")}
                                for c in d["controls"]]}
        for c in payload["controls"]:
            if c["control_id"] == target:
                c["tef_red"], c["vuln_red"], c["lm_red"] = f(row["tef_red"]), f(row["vuln_red"]), f(row["lm_red"])
        new = save_scenario(ctx, payload, sid, origin="ai_accepted", link_origins={target: "ai_accepted"})
        ctx.conn.execute(
            """UPDATE scenario_controls SET origin = 'ai_accepted'
               WHERE scenario_id = %s AND version = %s AND control_id = %s""",
            (sid, new["version"], as_uuid(target)))
    ctx.conn.execute("UPDATE control_suggestions SET status = %s, decided_by = %s, decided_at = now() WHERE id = %s AND org_id = %s",
                     ("accepted" if approve else "rejected", ctx.user_id, suggestion_id, ctx.org_id))
    audit(ctx, "ai_control_suggestion_accepted" if approve else "ai_control_suggestion_rejected",
          {"suggestion_id": suggestion_id, "scenario_id": sid, "control_id": str(row["control_id"])})
    return list_control_effects(ctx.conn, ctx.org_id, sid) or []  # type: ignore[arg-type]


# ---- sources attached to one control in one scenario ----------------------------------------------------------------
def _link_evidence(conn: psycopg.Connection, org_id: str, sid: str, cid: str) -> list[dict]:
    rows = conn.execute(
        """SELECT e.id, e.title, e.url FROM scenario_control_evidence l JOIN evidence e ON e.id = l.evidence_id
           WHERE l.org_id = %s AND l.scenario_id = %s AND l.control_id = %s ORDER BY e.title""",
        (org_id, as_uuid(sid), as_uuid(cid))).fetchall()
    return [{"id": str(r["id"]), "title": r["title"], "url": r["url"]} for r in rows]


def attach_control_evidence(ctx: Ctx, sid: str, cid: str, evidence_id: str) -> list[dict]:
    """Attach one source from the library to one control link. The source stays in the library."""
    d = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not d:
        raise HTTPException(404, "Scenario not found")
    if as_uuid(cid) not in {c["control_id"] for c in d["controls"]}:
        raise HTTPException(422, "That control is not linked to this scenario.")
    ev = ctx.conn.execute("SELECT id FROM evidence WHERE id = %s AND org_id = %s", (as_uuid(evidence_id), ctx.org_id)).fetchone()
    if not ev:
        raise HTTPException(404, "Source not found")
    ctx.conn.execute(
        """INSERT INTO scenario_control_evidence (org_id, scenario_id, control_id, evidence_id, added_by)
           VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
        (ctx.org_id, as_uuid(sid), as_uuid(cid), as_uuid(evidence_id), ctx.user_id))
    audit(ctx, "control_evidence_attached", {"scenario_id": sid, "control_id": cid, "evidence_id": evidence_id})
    return _link_evidence(ctx.conn, ctx.org_id, sid, cid)  # type: ignore[arg-type]


def detach_control_evidence(ctx: Ctx, sid: str, cid: str, evidence_id: str) -> list[dict]:
    """Remove one source from one control link. The source stays in the library."""
    if not detail(ctx.conn, ctx.org_id, sid):  # type: ignore[arg-type]
        raise HTTPException(404, "Scenario not found")
    ctx.conn.execute(
        """DELETE FROM scenario_control_evidence
           WHERE org_id = %s AND scenario_id = %s AND control_id = %s AND evidence_id = %s""",
        (ctx.org_id, as_uuid(sid), as_uuid(cid), as_uuid(evidence_id)))
    audit(ctx, "control_evidence_detached", {"scenario_id": sid, "control_id": cid, "evidence_id": evidence_id})
    return _link_evidence(ctx.conn, ctx.org_id, sid, cid)  # type: ignore[arg-type]


# ---- workbook imports ------------------------------------------------------------------------------------------------
def _import_job_dict(r: dict, preview: dict | None = None, report: dict | None = None) -> dict:
    return {"id": r["id"], "filename": r["filename"], "status": r["status"], "step": r["step"],
            "preview": preview if preview is not None else (r["preview"] if isinstance(r["preview"], dict) else {}),
            "report": report if report is not None else (r["report"] if isinstance(r["report"], dict) else {}),
            "created_at": r["created_at"].isoformat(),
            "imported_at": r["imported_at"].isoformat() if r["imported_at"] else None,
            "created_by": r["created_by_name"] or r["created_by_email"] or ""}


def save_import_job(ctx: Ctx, filename: str, preview: dict) -> dict:
    """Keep the preview of one upload. Nothing in the register or the library changes here."""
    row = ctx.conn.execute(
        """INSERT INTO import_jobs (org_id, filename, preview, created_by) VALUES (%s, %s, %s, %s)
           RETURNING id""", (ctx.org_id, filename[:255], Jsonb(preview), ctx.user_id)).fetchone()
    job_id = row["id"]
    for r in preview.get("rows") or []:
        ctx.conn.execute(
            """INSERT INTO import_rows (job_id, org_id, sheet, row_no, kind, status, message, payload)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (job_id, ctx.org_id, str(r.get("sheet") or "")[:200], r.get("row_no"), str(r.get("kind") or "")[:40],
             r.get("status") or "ok", str(r.get("message") or "")[:2000], Jsonb(r.get("payload") or {})))
    audit(ctx, "import_previewed", {"job_id": job_id, "filename": filename, "counts": preview.get("counts")})
    out = get_import_job(ctx.conn, ctx.org_id, int(job_id))  # type: ignore[arg-type]
    assert out is not None
    return out


def _job_row_sql() -> str:
    return """SELECT j.*, u.name AS created_by_name, u.email AS created_by_email
              FROM import_jobs j LEFT JOIN users u ON u.id = j.created_by"""


def list_import_jobs(conn: psycopg.Connection, org_id: str) -> list[dict]:
    rows = conn.execute(_job_row_sql() + " WHERE j.org_id = %s ORDER BY j.created_at DESC, j.id DESC LIMIT 50", (org_id,)).fetchall()
    out = []
    for r in rows:
        preview = r["preview"] if isinstance(r["preview"], dict) else {}
        out.append({"id": r["id"], "filename": r["filename"], "status": r["status"], "step": r["step"],
                    "counts": preview.get("counts") or {}, "created_at": r["created_at"].isoformat(),
                    "imported_at": r["imported_at"].isoformat() if r["imported_at"] else None,
                    "created_by": r["created_by_name"] or r["created_by_email"] or ""})
    return out


def get_import_job(conn: psycopg.Connection, org_id: str, job_id: int) -> dict | None:
    r = conn.execute(_job_row_sql() + " WHERE j.id = %s AND j.org_id = %s", (job_id, org_id)).fetchone()
    return _import_job_dict(r) if r else None


def set_import_step(ctx: Ctx, job_id: int, step: int) -> dict:
    """Remember where the person stopped, so the page can resume at the same step."""
    cur = ctx.conn.execute("SELECT status FROM import_jobs WHERE id = %s AND org_id = %s FOR UPDATE",
                           (job_id, ctx.org_id)).fetchone()
    if not cur:
        raise HTTPException(404, "Import not found")
    if cur["status"] != "preview":
        raise HTTPException(409, "This import is already finished.")
    ctx.conn.execute("UPDATE import_jobs SET step = %s WHERE id = %s AND org_id = %s", (step, job_id, ctx.org_id))
    out = get_import_job(ctx.conn, ctx.org_id, job_id)  # type: ignore[arg-type]
    assert out is not None
    return out


def _valid_ranges(ranges: dict) -> bool:
    for k in FACTORS:
        v = ranges.get(k)
        if not isinstance(v, (list, tuple)) or len(v) != 3:
            return False
        try:
            lo, mid, hi = (float(x) for x in v)
        except (TypeError, ValueError):
            return False
        if not (0 <= lo <= mid <= hi):
            return False
    return True


def run_import(ctx: Ctx, job_id: int) -> dict:
    """Apply the preview that a person approved. Settings, then controls, then complete scenarios.
    A row that does not fit is skipped, with a plain reason. Nothing is overwritten silently."""
    job = ctx.conn.execute("SELECT * FROM import_jobs WHERE id = %s AND org_id = %s FOR UPDATE",
                           (job_id, ctx.org_id)).fetchone()
    if not job:
        raise HTTPException(404, "Import not found")
    if job["status"] != "preview":
        raise HTTPException(409, "This import is already finished.")
    preview = job["preview"] if isinstance(job["preview"], dict) else {}
    report = {"settings": 0, "controls_created": 0, "controls_skipped": 0, "scenarios_created": 0,
              "scenarios_skipped": 0, "items": []}

    clean = {k: v for k, v in (preview.get("settings") or {}).items() if k in DEFAULT_SETTINGS}
    if clean:
        st = get_settings(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
        st.update(clean)
        save_settings(ctx, st)
        report["settings"] = len(clean)

    pid = default_project(ctx.conn, ctx.org_id)
    codes = {r["code"].lower() for r in ctx.conn.execute("SELECT code FROM controls WHERE org_id = %s AND project_id = %s",
                                                         (ctx.org_id, pid)).fetchall()}
    for c in preview.get("controls") or []:
        code = str(c.get("code") or "").strip()
        name = str(c.get("name") or "").strip()
        if not code or not name:
            report["controls_skipped"] += 1
            report["items"].append({"kind": "control", "name": code or name or "(no code)", "status": "skipped",
                                    "message": "The row has no code or no name."})
            continue
        if code.lower() in codes:
            report["controls_skipped"] += 1
            report["items"].append({"kind": "control", "name": code, "status": "skipped",
                                    "message": "A control with this code already exists."})
            continue
        try:
            create_control(ctx, {"project_id": pid, "code": code, "name": name, "description": str(c.get("description") or ""),
                                 "status": c.get("status") or "not_implemented", "tef_red": _fraction(c, "tef_red"),
                                 "vuln_red": _fraction(c, "vuln_red"), "lm_red": _fraction(c, "lm_red"),
                                 "coverage": c.get("coverage"), "cost": c.get("cost")})
        except HTTPException as e:
            report["controls_skipped"] += 1
            report["items"].append({"kind": "control", "name": code, "status": "skipped", "message": str(e.detail)})
            continue
        codes.add(code.lower())
        report["controls_created"] += 1
        report["items"].append({"kind": "control", "name": code, "status": "created", "message": name})

    scodes = {r["code"].lower() for r in ctx.conn.execute("SELECT code FROM scenarios WHERE org_id = %s AND project_id = %s",
                                                          (ctx.org_id, pid)).fetchall()}
    for s in preview.get("scenarios") or []:
        code = str(s.get("code") or "").strip()
        name = str(s.get("name") or "").strip()
        ranges = s.get("ranges") if isinstance(s.get("ranges"), dict) else {}
        if not name or not _valid_ranges(ranges):
            report["scenarios_skipped"] += 1
            report["items"].append({"kind": "scenario", "name": code or name or "(no name)", "status": "skipped",
                                    "message": "The four ranges are not complete or not in order."})
            continue
        if code and code.lower() in scodes:
            report["scenarios_skipped"] += 1
            report["items"].append({"kind": "scenario", "name": code, "status": "skipped",
                                    "message": "A scenario with this code already exists."})
            continue
        payload = {"project_id": pid, "code": code or None, "name": name[:200], "description": str(s.get("description") or "")[:2000],
                   **{k: [float(x) for x in ranges[k]] for k in FACTORS}, "controls": []}
        try:
            out = save_scenario(ctx, payload, None, origin="analyst")
        except HTTPException as e:
            report["scenarios_skipped"] += 1
            report["items"].append({"kind": "scenario", "name": code or name, "status": "skipped", "message": str(e.detail)})
            continue
        scodes.add(out["code"].lower())
        report["scenarios_created"] += 1
        report["items"].append({"kind": "scenario", "name": out["code"], "status": "created", "message": name})

    ctx.conn.execute(
        """UPDATE import_jobs SET status = 'imported', step = 6, report = %s, imported_at = now()
           WHERE id = %s AND org_id = %s""", (Jsonb(report), job_id, ctx.org_id))
    audit(ctx, "import_applied", {"job_id": job_id, "report": {k: v for k, v in report.items() if k != "items"}})
    out = get_import_job(ctx.conn, ctx.org_id, job_id)  # type: ignore[arg-type]
    assert out is not None
    return out


# ---- risk candidates (AI proposals for the register) ----------------------------------------------------------------
def _candidate_dict(r: dict) -> dict:
    ranges = r["ranges"] if isinstance(r["ranges"], dict) else {}
    return {"id": r["id"], "name": r["name"], "description": r["description"], "asset": r["asset"],
            "actor": r["actor"], "relevance": r["relevance"], "control_gap": r["control_gap"],
            "regulator": r["regulator"], "overlap": r["overlap"],
            "fills": r["fills"] if isinstance(r["fills"], list) else [],
            "needs": r["needs"] if isinstance(r["needs"], list) else [],
            "ranges": ranges, "status": r["status"],
            "scenario_id": str(r["scenario_id"]) if r["scenario_id"] else None,
            "overlap_scenario_id": str(r["overlap_scenario_id"]) if r["overlap_scenario_id"] else None,
            "overlap_code": r.get("overlap_code") or "", "drafted_code": r.get("drafted_code") or "",
            "created_at": r["created_at"].isoformat(), "created_by": r["created_by_name"] or ""}


def _candidate_rows(conn: psycopg.Connection, org_id: str, where: str, params: tuple) -> list[dict]:
    rows = conn.execute(
        f"""SELECT rc.*, u.name AS created_by_name, s1.code AS overlap_code, s2.code AS drafted_code
            FROM risk_candidates rc LEFT JOIN users u ON u.id = rc.created_by
            LEFT JOIN scenarios s1 ON s1.id = rc.overlap_scenario_id
            LEFT JOIN scenarios s2 ON s2.id = rc.scenario_id
            WHERE rc.org_id = %s AND {where} ORDER BY rc.created_at DESC, rc.id DESC LIMIT 100""",
        (org_id, *params)).fetchall()
    return [_candidate_dict(r) for r in rows]


def list_risk_candidates(conn: psycopg.Connection, org_id: str) -> list[dict]:
    return _candidate_rows(conn, org_id, "rc.status = 'new'", ())


def save_risk_candidates(ctx: Ctx, items: list[dict]) -> list[dict]:
    """Keep the risks the AI proposed. A person drafts or dismisses each one."""
    ids: list[int] = []
    for it in items:
        args = it.get("args") if isinstance(it.get("args"), dict) else it
        name = str(args.get("name") or "").strip()[:200]
        if not name:
            continue
        ranges = args.get("ranges") if isinstance(args.get("ranges"), dict) else {
            k: args.get(k) for k in FACTORS if isinstance(args.get(k), (list, tuple))}
        relevance = str(args.get("relevance") or "medium").lower()
        row = ctx.conn.execute(
            """INSERT INTO risk_candidates (org_id, name, description, asset, actor, relevance, control_gap, regulator,
                                             overlap, fills, needs, ranges, created_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (ctx.org_id, name, str(args.get("description") or "")[:2000], str(args.get("asset") or "")[:300],
             str(args.get("actor") or "")[:300], relevance if relevance in ("high", "medium", "low") else "medium",
             str(args.get("control_gap") or "")[:1000], str(args.get("regulator") or "")[:500],
             str(args.get("overlap") or "")[:500], Jsonb(args.get("fills") or []), Jsonb(args.get("needs") or []),
             Jsonb(ranges), ctx.user_id)).fetchone()
        ids.append(row["id"])
    if ids:
        audit(ctx, "risk_candidates_saved", {"ids": ids, "count": len(ids)})
    if not ids:
        return []
    return _candidate_rows(ctx.conn, ctx.org_id, "rc.id = ANY(%s::bigint[])", (ids,))  # type: ignore[arg-type]


def draft_risk_candidate(ctx: Ctx, candidate_id: int, project_id: str | None = None) -> dict:
    """Turn one candidate into a draft scenario. A person asked for this, so the ranges are ai_unreviewed."""
    row = ctx.conn.execute("SELECT * FROM risk_candidates WHERE id = %s AND org_id = %s FOR UPDATE",
                           (candidate_id, ctx.org_id)).fetchone()
    if not row:
        raise HTTPException(404, "Candidate not found")
    if row["status"] != "new":
        raise HTTPException(409, f"This candidate was already {row['status']}.")
    ranges = row["ranges"] if isinstance(row["ranges"], dict) else {}
    if not _valid_ranges(ranges):
        raise HTTPException(422, "The four ranges are not complete or not in order. Dismiss this candidate and ask the AI again.")
    payload = {"project_id": project_id, "name": str(row["name"])[:200], "description": str(row["description"] or "")[:2000],
               **{k: [float(x) for x in ranges[k]] for k in FACTORS}, "controls": []}
    out = save_scenario(ctx, payload, None, origin="ai_unreviewed")
    ctx.conn.execute("""UPDATE risk_candidates SET status = 'drafted', scenario_id = %s, decided_by = %s, decided_at = now()
                      WHERE id = %s AND org_id = %s""", (as_uuid(out["id"]), ctx.user_id, candidate_id, ctx.org_id))
    audit(ctx, "risk_candidate_drafted", {"candidate_id": candidate_id, "scenario_id": out["id"], "code": out["code"]})
    return out


def dismiss_risk_candidate(ctx: Ctx, candidate_id: int) -> dict:
    """A person dismisses one candidate. No scenario is created."""
    row = ctx.conn.execute("SELECT status FROM risk_candidates WHERE id = %s AND org_id = %s FOR UPDATE",
                           (candidate_id, ctx.org_id)).fetchone()
    if not row:
        raise HTTPException(404, "Candidate not found")
    if row["status"] != "new":
        raise HTTPException(409, f"This candidate was already {row['status']}.")
    ctx.conn.execute("""UPDATE risk_candidates SET status = 'dismissed', decided_by = %s, decided_at = now()
                      WHERE id = %s AND org_id = %s""", (ctx.user_id, candidate_id, ctx.org_id))
    audit(ctx, "risk_candidate_dismissed", {"candidate_id": candidate_id})
    rows = _candidate_rows(ctx.conn, ctx.org_id, "rc.id = %s", (candidate_id,))  # type: ignore[arg-type]
    return rows[0] if rows else {"id": candidate_id}