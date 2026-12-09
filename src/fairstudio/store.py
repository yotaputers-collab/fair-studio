"""Reading and writing settings, the control library, scenarios (versioned), runs and the portfolio dashboard.
All functions run on the request's connection, which is already scoped to one organisation (row-level security)."""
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


# ---- control library -----------------------------------------------------------------------------------------------
def control_dict(r: dict) -> dict:
    return {"id": str(r["id"]), "code": r["code"], "name": r["name"], "description": r["description"], "status": r["status"],
            "tef_red": f(r["tef_red"]), "vuln_red": f(r["vuln_red"]), "lm_red": f(r["lm_red"]), "coverage": f(r["coverage"]),
            "cost": f(r["cost"]), "archived": r["archived"], "used_in": r.get("used_in", 0), "updated_at": r["updated_at"].isoformat()}


_USED = """(SELECT count(DISTINCT s.id) FROM scenario_controls sc JOIN scenarios s ON s.id = sc.scenario_id AND sc.version = s.current_version
            WHERE sc.control_id = c.id AND s.archived_at IS NULL)"""


def list_controls(conn: psycopg.Connection, org_id: str, include_archived: bool) -> list[dict]:
    rows = conn.execute(f"SELECT c.*, {_USED} AS used_in FROM controls c WHERE c.org_id = %s AND (%s OR NOT c.archived) ORDER BY c.code",
                        (org_id, include_archived)).fetchall()
    return [control_dict(r) for r in rows]


def get_control(conn: psycopg.Connection, org_id: str, cid: str) -> dict | None:
    r = conn.execute(f"SELECT c.*, {_USED} AS used_in FROM controls c WHERE c.id = %s AND c.org_id = %s", (as_uuid(cid), org_id)).fetchone()
    return control_dict(r) if r else None


def create_control(ctx: Ctx, p: dict) -> dict:
    try:
        row = ctx.conn.execute(
            """INSERT INTO controls (org_id, code, name, description, status, tef_red, vuln_red, lm_red, coverage, cost)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (ctx.org_id, p["code"], p["name"], p["description"], p["status"], p["tef_red"], p["vuln_red"], p["lm_red"], p["coverage"], p["cost"])).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, f"A control with code {p['code']} already exists")
    audit(ctx, "control_created", {"control_id": str(row["id"]), "code": p["code"], "status": p["status"]})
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


# ---- scenarios -----------------------------------------------------------------------------------------------------
def _link_dict(r: dict) -> dict:
    default = {"tef": f(r["d_tef"]), "vuln": f(r["d_vuln"]), "lm": f(r["d_lm"])}
    over = {"tef": f(r["tef_red"]), "vuln": f(r["vuln_red"]), "lm": f(r["lm_red"])}
    return {"control_id": str(r["control_id"]), "code": r["code"], "name": r["name"], "status": r["status"], "archived": r["archived"],
            "coverage": f(r["coverage"]), "note": r["note"], "tef_red": over["tef"], "vuln_red": over["vuln"], "lm_red": over["lm"],
            "default": default, "effective": {k: (over[k] if over[k] is not None else default[k]) for k in default}}


def detail(conn: psycopg.Connection, org_id: str, sid: str, version: int | None = None) -> dict | None:
    s = conn.execute("""SELECT s.*, u.name AS created_by_name FROM scenarios s LEFT JOIN users u ON u.id = s.created_by
                        WHERE s.id = %s AND s.org_id = %s""", (as_uuid(sid), org_id)).fetchone()
    if not s:
        return None
    v = version or s["current_version"]
    inputs = {r["factor"]: [f(r["min_v"]), f(r["likely_v"]), f(r["max_v"])] for r in conn.execute(
        "SELECT factor, min_v, likely_v, max_v FROM scenario_inputs WHERE scenario_id = %s AND version = %s", (sid, v)).fetchall()}
    links = conn.execute(
        """SELECT sc.control_id, sc.tef_red, sc.vuln_red, sc.lm_red, sc.note, c.code, c.name, c.status, c.coverage, c.archived,
                  c.tef_red AS d_tef, c.vuln_red AS d_vuln, c.lm_red AS d_lm
           FROM scenario_controls sc JOIN controls c ON c.id = sc.control_id WHERE sc.scenario_id = %s AND sc.version = %s ORDER BY c.code""",
        (sid, v)).fetchall()
    return {"id": str(s["id"]), "code": s["code"], "name": s["name"], "description": s["description"], "status": s["status"],
            "archived": s["archived_at"] is not None, "version": v, "current_version": s["current_version"],
            "created_by": s["created_by_name"] or "", "created_at": s["created_at"].isoformat(), "updated_at": s["updated_at"].isoformat(),
            **inputs, "controls": [_link_dict(r) for r in links]}


def list_scenarios(conn: psycopg.Connection, org_id: str, include_archived: bool) -> list[dict]:
    rows = conn.execute(
        """SELECT s.id, s.code, s.name, s.status, s.current_version, s.archived_at, s.updated_at, u.name AS created_by_name,
                  r.version AS run_version, r.created_at AS run_at,
                  (r.result -> 'results' -> 'current' ->> 'mean')::float AS run_residual,
                  (r.result -> 'results' -> 'inherent' ->> 'mean')::float AS run_inherent
           FROM scenarios s LEFT JOIN users u ON u.id = s.created_by
           LEFT JOIN LATERAL (SELECT * FROM simulations sm WHERE sm.scenario_id = s.id ORDER BY sm.created_at DESC LIMIT 1) r ON true
           WHERE s.org_id = %s AND (%s OR s.archived_at IS NULL) ORDER BY s.code""", (org_id, include_archived)).fetchall()
    return [{"id": str(r["id"]), "code": r["code"], "name": r["name"], "status": r["status"], "version": r["current_version"],
             "archived": r["archived_at"] is not None, "updated_at": r["updated_at"].isoformat(), "created_by": r["created_by_name"] or "",
             "last_run": None if r["run_at"] is None else {"at": r["run_at"].isoformat(), "version": r["run_version"],
                                                          "residual": r["run_residual"], "inherent": r["run_inherent"],
                                                          "stale": r["run_version"] != r["current_version"]}} for r in rows]


def _next_code(conn: psycopg.Connection, org_id: str) -> str:
    nums = [int(m.group(1)) for r in conn.execute("SELECT code FROM scenarios WHERE org_id = %s", (org_id,)).fetchall()
            if (m := re.fullmatch(r"SCN-(\d+)", r["code"]))]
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


def _check_links(ctx: Ctx, links: list[dict], current: dict | None) -> None:
    ids = [as_uuid(l["control_id"]) for l in links]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "A control can only be added once")
    if not ids:
        return
    rows = {str(r["id"]): r for r in ctx.conn.execute("SELECT id, archived FROM controls WHERE org_id = %s AND id = ANY(%s::uuid[])", (ctx.org_id, ids)).fetchall()}
    already = {c["control_id"] for c in (current or {}).get("controls", [])}
    for i in ids:
        if i not in rows:
            raise HTTPException(422, "One of the controls is not in this organisation's library")
        if rows[i]["archived"] and i not in already:
            raise HTTPException(422, "An archived control cannot be added to a scenario")


def _write_version(ctx: Ctx, sid: str, version: int, p: dict) -> None:
    for k in FACTORS:
        lo, mid, hi = p[k]
        ctx.conn.execute("""INSERT INTO scenario_inputs (org_id, scenario_id, version, factor, min_v, likely_v, max_v, origin)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, 'analyst')""", (ctx.org_id, sid, version, k, lo, mid, hi))
    for l in p["controls"]:
        ctx.conn.execute("""INSERT INTO scenario_controls (org_id, scenario_id, version, control_id, tef_red, vuln_red, lm_red, note)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                         (ctx.org_id, sid, version, as_uuid(l["control_id"]), l["tef_red"], l["vuln_red"], l["lm_red"], l["note"]))


def save_scenario(ctx: Ctx, p: dict, sid: str | None) -> dict:
    _validate(p)
    if sid is None:
        _check_links(ctx, p["controls"], None)
        code = (p.get("code") or "").strip() or _next_code(ctx.conn, ctx.org_id)  # type: ignore[arg-type]
        try:
            row = ctx.conn.execute("""INSERT INTO scenarios (org_id, code, name, description, status, created_by, current_version)
                                      VALUES (%s, %s, %s, %s, 'draft', %s, 1) RETURNING id""",
                                   (ctx.org_id, code, p["name"], p["description"], ctx.user_id)).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, f"A scenario with code {code} already exists")
        sid = str(row["id"])
        _write_version(ctx, sid, 1, p)
        audit(ctx, "scenario_created", {"scenario_id": sid, "code": code})
        return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]

    cur = ctx.conn.execute("SELECT current_version, archived_at FROM scenarios WHERE id = %s AND org_id = %s FOR UPDATE", (as_uuid(sid), ctx.org_id)).fetchone()
    if not cur:
        raise HTTPException(404, "Scenario not found")
    if cur["archived_at"]:
        raise HTTPException(409, "An archived scenario cannot be edited. Restore it first.")
    if p.get("version") != cur["current_version"]:
        raise HTTPException(409, "Someone else changed this scenario since you opened it. Reload it to see their changes.")
    existing = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    _check_links(ctx, p["controls"], existing)
    changed = _norm(existing) != _norm(p)  # type: ignore[arg-type]
    version = cur["current_version"] + (1 if changed else 0)
    if changed:
        _write_version(ctx, sid, version, p)
    ctx.conn.execute("UPDATE scenarios SET name = %s, description = %s, current_version = %s, updated_at = now() WHERE id = %s",
                     (p["name"], p["description"], version, sid))
    audit(ctx, "scenario_updated", {"scenario_id": sid, "code": existing["code"], "version": version, "new_version": changed})  # type: ignore[index]
    return detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type,return-value]


def duplicate_scenario(ctx: Ctx, sid: str) -> dict:
    src = detail(ctx.conn, ctx.org_id, sid)  # type: ignore[arg-type]
    if not src:
        raise HTTPException(404, "Scenario not found")
    payload = {"name": f"{src['name']} (copy)"[:200], "description": src["description"], **{k: src[k] for k in FACTORS},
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
    cur = ctx.conn.execute("SELECT status, archived_at FROM scenarios WHERE id = %s AND org_id = %s FOR UPDATE",
                           (as_uuid(sid), ctx.org_id)).fetchone()
    if not cur:
        raise HTTPException(404, "Scenario not found")
    if cur["archived_at"]:
        raise HTTPException(409, "An archived scenario cannot be sent for review.")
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
           FROM evidence e LEFT JOIN users u ON u.id = e.added_by WHERE e.org_id = %s ORDER BY e.added_at DESC""",
        (org_id,)).fetchall()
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
             "created_at": r["created_at"].isoformat(), "run_by": r["who"] or r["email"] or "", "current": r["cur"], "inherent": r["inh"]} for r in rows]


def get_run(conn: psycopg.Connection, org_id: str, sid: str, run_id: str) -> dict | None:
    r = conn.execute("""SELECT sm.*, s.code, s.name FROM simulations sm JOIN scenarios s ON s.id = sm.scenario_id
                        WHERE sm.id = %s AND sm.scenario_id = %s AND sm.org_id = %s""", (as_uuid(run_id), as_uuid(sid), org_id)).fetchone()
    if not r:
        return None
    return {**r["result"], "run_id": str(r["id"]), "created_at": r["created_at"].isoformat(), "request": r["request"],
            "scenario": {"id": sid, "code": r["code"], "name": r["name"], "version": r["version"]}}


# ---- dashboard -----------------------------------------------------------------------------------------------------
def _seed(sid: str, version: int) -> int:
    """Each scenario gets its own random stream, so scenarios are independent when added together."""
    return int(hashlib.sha256(f"{sid}:{version}".encode()).hexdigest()[:8], 16) % 2**31


def dashboard(conn: psycopg.Connection, org_id: str, include_drafts: bool | None) -> dict:
    st = get_settings(conn, org_id)
    inc = st["include_drafts"] if include_drafts is None else include_drafts
    ids = [str(r["id"]) for r in conn.execute(
        "SELECT id FROM scenarios WHERE org_id = %s AND archived_at IS NULL AND (%s OR status = 'approved') ORDER BY code", (org_id, inc)).fetchall()]
    excluded = conn.execute("SELECT count(*) AS n FROM scenarios WHERE org_id = %s AND archived_at IS NULL AND status <> 'approved'", (org_id,)).fetchone()["n"] if not inc else 0
    n, dist = int(st["iterations"]), st["distribution"]
    per, cur_sum, inh_sum = [], None, None
    for sid in ids:
        d = detail(conn, org_id, sid)
        assert d is not None
        L = simcore.losses(engine_dict(d, st), n, _seed(sid, d["version"]), dist)
        cur, inh = Result(L["current"]), Result(L["inherent"])
        per.append({"id": sid, "code": d["code"], "name": d["name"], "status": d["status"], "version": d["version"],
                    "inherent": inh.mean, "residual": cur.mean, "effectiveness": (1 - cur.mean / inh.mean) if inh.mean else 0.0,
                    "p90": cur.p90, "p95": cur.p95, "level": level_for(cur.mean, st)})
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
    return {"settings": st, "include_drafts": inc, "excluded": int(excluded), "n": n, "distribution": dist, "scenarios": per, "portfolio": portfolio}
