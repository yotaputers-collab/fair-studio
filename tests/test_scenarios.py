import pytest
from conftest import PW, make_client, needs_db

pytestmark = needs_db
BASE = dict(name="Phishing attack", description="staff credential theft", tef=[8, 24, 52], vuln=[0.12, 0.31, 0.58],
            primary=[30e6, 80e6, 250e6], secondary=[7.5e6, 12e6, 34e6])
LIB = [("CTRL-015", "O365 Advanced Threat Protection", "not_implemented", 0.45, 0.2, 0.1), ("CTRL-003", "MFA for all users", "not_implemented", 0, 0.7, 0),
       ("CTRL-004", "Security awareness training", "implemented", 0.25, 0.25, 0), ("CTRL-005", "Phishing simulation program", "not_implemented", 0.2, 0.2, 0),
       ("CTRL-011", "Incident response plan", "implemented", 0.1, 0.2, 0.4)]


def add_control(c, code, name="Control", status="not_implemented", tef=0.0, vuln=0.0, lm=0.0, **kw):
    r = c.post("/controls", json={"code": code, "name": name, "status": status, "tef_red": tef, "vuln_red": vuln, "lm_red": lm, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def scn01(c, **over):
    """SCN-01 from the workbook, with its five controls in the library."""
    lib = {code: add_control(c, code, name, st, t, v, l) for code, name, st, t, v, l in LIB}
    body = {**BASE, "controls": [{"control_id": x["id"]} for x in lib.values()], **over}
    r = c.post("/scenarios", json=body)
    assert r.status_code == 201, r.text
    return r.json(), lib


def mean(run):
    return run["results"]["current"]["mean"]


def test_settings_have_the_workbook_defaults_and_only_admins_change_them(world):
    admin = world.signed_in(); analyst = world.member(admin, "an", "analyst")
    s = admin.get("/orgs/current/settings").json()
    assert (s["appetite_annual"], s["level_medium"], s["level_high"], s["level_critical"], s["distribution"], s["include_drafts"]) == (5e7, 5e7, 2e8, 4e8, "triangular", True)
    new = {**s, "appetite_annual": 80e6, "iterations": 5000, "distribution": "pert"}
    assert admin.put("/orgs/current/settings", json=new).json()["appetite_annual"] == 80e6
    assert admin.get("/orgs/current/settings").json()["iterations"] == 5000
    assert admin.put("/orgs/current/settings", json={**new, "level_high": 10e6}).status_code == 422       # levels must rise
    assert admin.put("/orgs/current/settings", json={**new, "iterations": 5}).status_code == 422
    assert analyst.put("/orgs/current/settings", json=new).status_code == 403
    assert analyst.get("/orgs/current/settings").json()["appetite_annual"] == 80e6
    world.org_b_admin(world.email("b-admin"))
    other = world.signed_in(world.email("b-admin"))
    assert other.get("/orgs/current/settings").json()["appetite_annual"] == 5e7                              # another organisation is unaffected


def test_control_library_rules(world):
    admin = world.signed_in(); viewer = world.member(admin, "vw", "viewer"); analyst = world.member(admin, "an", "analyst")
    c = add_control(analyst, "CTRL-1", "MFA", vuln=0.7)
    assert viewer.get("/controls").json()[0]["code"] == "CTRL-1" and viewer.post("/controls", json={"code": "X", "name": "x"}).status_code == 403
    assert analyst.post("/controls", json={"code": "CTRL-1", "name": "again"}).status_code == 409
    assert analyst.post("/controls", json={"code": "X", "name": "x", "tef_red": 1.5}).status_code == 422
    assert analyst.post("/controls", json={"code": " ", "name": "x"}).status_code == 422
    r = analyst.patch(f"/controls/{c['id']}", json={"status": "partial", "coverage": 0.4, "cost": 5e6}).json()
    assert (r["status"], r["coverage"], r["cost"]) == ("partial", 0.4, 5e6)
    assert analyst.patch(f"/controls/{c['id']}", json={"coverage": None}).json()["coverage"] is None      # null clears it
    assert analyst.patch(f"/controls/{c['id']}", json={"vuln_red": 0.9}).json()["status"] == "partial"      # omitted fields stay
    assert viewer.patch(f"/controls/{c['id']}", json={"status": "implemented"}).status_code == 403
    assert analyst.patch("/controls/not-a-uuid", json={"name": "x"}).status_code == 404
    unused = add_control(analyst, "CTRL-2", "Spare")
    assert analyst.patch(f"/controls/{unused['id']}", json={"archived": True}).json()["archived"] is True
    assert [x["code"] for x in analyst.get("/controls").json()] == ["CTRL-1"]
    assert len(analyst.get("/controls?include_archived=true").json()) == 2
    s = analyst.post("/scenarios", json={**BASE, "controls": [{"control_id": c["id"]}]}).json()
    assert analyst.get("/controls").json()[0]["used_in"] == 1
    refuse = analyst.patch(f"/controls/{c['id']}", json={"archived": True})
    assert refuse.status_code == 409 and "used in 1 scenario" in refuse.json()["detail"]
    assert analyst.post("/scenarios", json={**BASE, "controls": [{"control_id": unused["id"]}]}).status_code == 422   # archived: cannot be added
    assert s["version"] == 1


def test_saving_makes_new_versions_only_when_something_real_changed(world):
    c = world.signed_in()
    s, lib = scn01(c)
    assert s["code"] == "SCN-01" and s["version"] == 1 and s["tef"] == [8, 24, 52] and len(s["controls"]) == 5
    assert c.post("/scenarios", json={**BASE, "controls": []}).json()["code"] == "SCN-02"
    assert c.post("/scenarios", json={**BASE, "code": "SCN-01", "controls": []}).status_code == 409
    body = {**BASE, "controls": [{"control_id": x["id"]} for x in lib.values()]}
    renamed = c.put(f"/scenarios/{s['id']}", json={**body, "name": "Phishing (renamed)", "version": 1}).json()
    assert renamed["name"] == "Phishing (renamed)" and renamed["version"] == 1                              # name only: no new version
    changed = c.put(f"/scenarios/{s['id']}", json={**body, "tef": [8, 30, 52], "version": 1}).json()
    assert changed["version"] == 2 and changed["tef"] == [8, 30, 52]
    assert len(world.q("SELECT 1 FROM scenario_inputs WHERE scenario_id = %s", s["id"])) == 8             # both versions kept
    stale = c.put(f"/scenarios/{s['id']}", json={**body, "version": 1})
    assert stale.status_code == 409 and "Someone else" in stale.json()["detail"]
    over = {**body, "version": 2, "controls": [{"control_id": lib["CTRL-003"]["id"], "vuln_red": 0.5, "note": "only half covered"}]}
    r = c.put(f"/scenarios/{s['id']}", json=over).json()
    link = r["controls"][0]
    assert r["version"] == 3 and link["effective"]["vuln"] == 0.5 and link["default"]["vuln"] == 0.7 and link["note"] == "only half covered"
    for bad in ({"tef": [9, 1, 5]}, {"vuln": [0.1, 0.5, 1.5]}, {"name": "  "}, {"tef": [1, 2]}, {"controls": [{"control_id": "00000000-0000-0000-0000-000000000000"}]},
                {"controls": [{"control_id": lib["CTRL-003"]["id"]}, {"control_id": lib["CTRL-003"]["id"]}]}):
        assert c.put(f"/scenarios/{s['id']}", json={**body, **bad, "version": 3}).status_code == 422, bad


def test_roles_and_organisation_separation(world):
    admin = world.signed_in(); s, _ = scn01(admin)
    viewer = world.member(admin, "vw", "viewer"); reviewer = world.member(admin, "rv", "reviewer")
    for who in (viewer, reviewer):
        assert who.get("/scenarios").status_code == 200 and who.get(f"/scenarios/{s['id']}").status_code == 200
        assert who.post("/scenarios", json={**BASE, "controls": []}).status_code == 403
        assert who.post(f"/scenarios/{s['id']}/run", json={}).status_code == 403
        assert who.patch(f"/scenarios/{s['id']}", json={"archived": True}).status_code == 403
        assert who.get("/dashboard").status_code == 200
    world.org_b_admin(world.email("other"))
    other = world.signed_in(world.email("other"))
    assert other.get("/scenarios").json() == [] and other.get("/controls").json() == []
    assert other.get(f"/scenarios/{s['id']}").status_code == 404
    assert other.put(f"/scenarios/{s['id']}", json={**BASE, "controls": [], "version": 1}).status_code == 404
    assert other.post(f"/scenarios/{s['id']}/run", json={}).status_code == 404
    assert other.get("/scenarios/not-a-uuid").status_code == 404
    assert other.get("/dashboard").json()["portfolio"] is None


def test_duplicate_archive_and_restore(world):
    c = world.signed_in(); s, _ = scn01(c)
    d = c.post(f"/scenarios/{s['id']}/duplicate").json()
    assert d["code"] == "SCN-02" and d["name"].endswith("(copy)") and d["version"] == 1 and d["tef"] == s["tef"] and len(d["controls"]) == 5
    assert c.patch(f"/scenarios/{d['id']}", json={"archived": True}).json()["archived"] is True
    assert [x["code"] for x in c.get("/scenarios").json()] == ["SCN-01"]
    assert len(c.get("/scenarios?include_archived=true").json()) == 2
    assert c.put(f"/scenarios/{d['id']}", json={**BASE, "controls": [], "version": 1}).status_code == 409
    assert c.post(f"/scenarios/{d['id']}/run", json={}).status_code == 409
    assert c.patch(f"/scenarios/{d['id']}", json={"archived": False}).json()["archived"] is False
    assert c.post(f"/scenarios/{d['id']}/run", json={"n": 500}).status_code == 200


def test_runs_are_saved_reproducible_and_follow_the_control_library(world):
    c = world.signed_in(); s, lib = scn01(c)
    run = c.post(f"/scenarios/{s['id']}/run", json={"n": 20000, "seed": 1}).json()
    analytic = 28 * 0.675 * (0.12 + 0.31 + 0.58) / 3 * 0.6 * ((30e6 + 80e6 + 250e6) / 3 + (7.5e6 + 12e6 + 34e6) / 3) * 0.6
    assert mean(run) == pytest.approx(analytic, rel=0.02) and run["scenario"]["version"] == 1 and run["distribution"] == "triangular"
    saved = c.get(f"/scenarios/{s['id']}/runs/{run['run_id']}").json()
    replay = c.post("/simulate", json={"scenario": saved["request"]["scenario"], "n": saved["request"]["n"], "seed": saved["request"]["seed"],
                                       "dist": saved["request"]["dist"], "appetite": saved["request"]["appetite"]}).json()
    assert replay["results"] == run["results"]                                  # the saved request reproduces the saved numbers exactly
    c.patch(f"/controls/{lib['CTRL-003']['id']}", json={"status": "implemented"})   # the library is the single source of truth
    after = c.post(f"/scenarios/{s['id']}/run", json={"n": 20000, "seed": 1}).json()
    assert mean(after) < 0.7 * mean(run)
    assert mean(c.get(f"/scenarios/{s['id']}/runs/{run['run_id']}").json()) == mean(run)          # the old run keeps its numbers
    runs = c.get(f"/scenarios/{s['id']}/runs").json()
    assert [r["run_id"] for r in runs] == [after["run_id"], run["run_id"]] and runs[0]["current"]["mean"] == mean(after)
    assert c.get("/scenarios").json()[0]["last_run"]["stale"] is False
    body = {**BASE, "controls": [{"control_id": x["id"]} for x in lib.values()], "version": 1, "tef": [8, 25, 52]}
    c.put(f"/scenarios/{s['id']}", json=body)
    assert c.get("/scenarios").json()[0]["last_run"]["stale"] is True                              # inputs changed since the last run
    uniform = c.post(f"/scenarios/{s['id']}/run", json={"n": 20000, "seed": 1, "dist": "uniform"}).json()
    assert uniform["distribution"] == "uniform" and mean(uniform) > mean(after)
    assert c.post(f"/scenarios/{s['id']}/run", json={"n": 5}).status_code == 422
    assert c.get(f"/scenarios/{s['id']}/runs/00000000-0000-0000-0000-000000000000").status_code == 404


def test_partly_implemented_controls_use_the_organisation_share_unless_the_control_says_otherwise(world):
    c = world.signed_in()
    a = add_control(c, "P-1", "Partial", status="partial", vuln=0.8)
    sid = c.post("/scenarios", json={**BASE, "controls": [{"control_id": a["id"]}]}).json()["id"]
    settings = c.get("/orgs/current/settings").json()
    run = lambda: mean(c.post(f"/scenarios/{sid}/run", json={"n": 5000, "seed": 3}).json())
    half = run()
    c.put("/orgs/current/settings", json={**settings, "partial_coverage": 0.25})
    quarter = run()
    assert quarter > half                                                                           # less coverage, more risk
    c.patch(f"/controls/{a['id']}", json={"coverage": 0.5})                                         # the control's own share wins
    assert run() == half


def test_dashboard_adds_scenarios_correctly(world):
    c = world.signed_in(); s1, lib = scn01(c)
    small = c.post("/scenarios", json={"name": "Small", "tef": [0.3, 0.5, 1], "vuln": [0.1, 0.3, 0.5], "primary": [1e6, 2e6, 4e6],
                                       "secondary": [0, 0, 0], "controls": []}).json()
    gone = c.post(f"/scenarios/{s1['id']}/duplicate").json()
    c.patch(f"/scenarios/{gone['id']}", json={"archived": True})
    d = c.get("/dashboard").json(); again = c.get("/dashboard").json()
    assert d == again and d["n"] == 10000 and d["include_drafts"] is True                           # stable between calls
    assert [x["code"] for x in d["scenarios"]] == ["SCN-01", small["code"]]                       # archived left out, biggest first
    p = d["portfolio"]
    assert p["residual"] == pytest.approx(sum(x["residual"] for x in d["scenarios"]), rel=1e-9)     # expected losses add
    assert p["p90"] < p["sum_of_p90"] and p["p95"] < sum(x["p95"] for x in d["scenarios"])         # percentiles do not
    assert d["scenarios"][0]["level"] == "HIGH" and d["scenarios"][1]["level"] == "LOW"
    assert p["appetite_status"] == "exceeds" and p["appetite_remaining"] < 0 and 0.9 < p["prob_exceed_appetite"] <= 1
    assert 0.5 < d["scenarios"][0]["effectiveness"] < 1 and len(p["exceedance"]) == 40
    # two identical scenarios behave as independent risks, not as one risk counted twice
    twin = c.post(f"/scenarios/{s1['id']}/duplicate").json()
    only = c.get("/dashboard").json()
    both = {x["code"]: x for x in only["scenarios"]}
    assert both[twin["code"]]["residual"] == pytest.approx(both["SCN-01"]["residual"], rel=0.1)
    c.put("/orgs/current/settings", json={**c.get("/orgs/current/settings").json(), "level_critical": 300e6, "level_high": 100e6})
    assert c.get("/dashboard").json()["scenarios"][0]["level"] == "CRITICAL"
    nodraft = c.get("/dashboard?include_drafts=false").json()                                       # nothing approved yet
    assert nodraft["portfolio"] is None and nodraft["excluded"] == 3 and nodraft["scenarios"] == []


def test_every_change_is_in_the_audit_trail(world):
    c = world.signed_in(); s, lib = scn01(c)
    c.patch(f"/controls/{lib['CTRL-003']['id']}", json={"status": "implemented"})
    c.post(f"/scenarios/{s['id']}/run", json={"n": 200})
    c.patch(f"/scenarios/{s['id']}", json={"archived": True})
    c.put("/orgs/current/settings", json=c.get("/orgs/current/settings").json())
    seen = {r["type"] for r in world.q("SELECT type FROM audit_log WHERE org_id = (SELECT id FROM organisations WHERE name = %s)", world.org_a)}
    assert {"control_created", "control_status_changed", "scenario_created", "scenario_run", "scenario_archived", "settings_updated"} <= seen
    changed = world.q("SELECT detail FROM audit_log WHERE type = 'control_status_changed'")[0]["detail"]
    assert (changed["from"], changed["to"], changed["affects_scenarios"]) == ("not_implemented", "implemented", 1)
