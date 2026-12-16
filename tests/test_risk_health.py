from fairstudio.store import FACTORS

BASE = dict(name="Phishing attack", description="staff credential theft", tef=[8, 24, 52], vuln=[0.12, 0.31, 0.58],
            primary=[30e6, 80e6, 250e6], secondary=[7.5e6, 12e6, 34e6])


def add_control(c, code="C-1", status="implemented"):
    r = c.post("/controls", json={"code": code, "name": "Control " + code, "status": status, "vuln_red": 0.5})
    assert r.status_code == 201, r.text
    return r.json()


def make_scenario(c, controls=()):
    r = c.post("/scenarios", json={**BASE, "controls": [{"control_id": x["id"]} for x in controls]})
    assert r.status_code == 201, r.text
    return r.json()


def health(c, sid):
    r = c.get(f"/scenarios/{sid}/health")
    assert r.status_code == 200, r.text
    return r.json()


def kinds(h):
    return {c["key"]: c["status"] for c in h["checks"]}


def test_a_scenario_with_no_controls_warns_but_has_no_fix(world):
    c = world.signed_in()
    s = make_scenario(c)
    h = health(c, s["id"])
    k = kinds(h)
    assert k["controls"] == "warn" and "evidence" not in k
    assert "fix" not in k.values() and h["ready"] is True


def test_controls_without_a_source_only_warn(world):
    c = world.signed_in()
    ctl = add_control(c)
    s = make_scenario(c, [ctl])
    h = health(c, s["id"])
    k = kinds(h)
    assert k["evidence"] == "warn" and "fix" not in k.values() and h["ready"] is True


def test_a_control_not_in_place_warns(world):
    c = world.signed_in()
    ctl = add_control(c, status="not_implemented")
    s = make_scenario(c, [ctl])
    k = kinds(health(c, s["id"]))
    assert k["not_implemented"] == "warn" and k["evidence"] == "warn"


def test_an_approved_sourced_scenario_is_ready(world):
    admin = world.signed_in()
    reviewer = world.member(admin, "rv", "reviewer")
    ctl = add_control(admin)
    s = make_scenario(admin, [ctl])
    org = world.q("SELECT id FROM organisations WHERE name = %s", world.org_a)[0]["id"]
    world.x("SELECT set_config('app.org_id', %s, false)", str(org))
    ev = world.q("INSERT INTO evidence (org_id, title) VALUES (%s, 'Source A') RETURNING id", org)[0]["id"]
    r = admin.post(f"/scenarios/{s['id']}/controls/{ctl['id']}/evidence", json={"evidence_id": str(ev)})
    assert r.status_code == 200, r.text
    assert admin.post(f"/scenarios/{s['id']}/submit").status_code == 200
    assert reviewer.post(f"/scenarios/{s['id']}/review", json={"decision": "approved", "comment": "ok"}).status_code == 200
    h = health(admin, s["id"])
    assert kinds(h) == {"ready": "ok"} and h["ready"] is True
    assert admin.get("/scenarios/00000000-0000-0000-0000-000000000000/health").status_code == 404


def test_drafting_a_candidate_marks_its_values_unreviewed(world):
    c = world.signed_in()
    org = world.q("SELECT id FROM organisations WHERE name = %s", world.org_a)[0]["id"]
    world.x("SELECT set_config('app.org_id', %s, false)", str(org))
    world.x("""INSERT INTO risk_candidates (org_id, name, description, asset, relevance, fills, needs, ranges)
               VALUES (%s, 'Supplier leaks records', 'bad vendor handling', 'Customer database', 'high',
                       '["tef","vuln"]'::jsonb, '["incident count"]'::jsonb,
                       '{"tef":[1,2,4],"vuln":[0.1,0.2,0.3],"primary":[1000000,2000000,4000000],"secondary":[0,100000,500000]}'::jsonb)""",
            org)
    cand = c.get("/risk-candidates").json()[0]
    drafted = c.post(f"/risk-candidates/{cand['id']}/draft")
    assert drafted.status_code == 201 and drafted.json()["code"].startswith("SCN-")
    d = drafted.json()
    assert d["origin"] == {k: "ai_unreviewed" for k in FACTORS}
    h = health(c, d["id"])
    assert kinds(h)["ai_values"] == "fix" and h["ready"] is False
    assert c.post(f"/risk-candidates/{cand['id']}/draft").status_code == 409
    assert c.post(f"/scenarios/{d['id']}/submit").status_code == 409  # unreviewed AI values block submit

    # A person accepts each AI value without changing the numbers. Then submit works.
    for k in FACTORS:
        assert c.post(f"/scenarios/{d['id']}/factors/{k}/accept").status_code == 200
    after = c.get(f"/scenarios/{d['id']}").json()
    assert after["origin"] == {k: "ai_accepted" for k in FACTORS} and after["version"] == d["version"]
    h = health(c, d["id"])
    assert "ai_values" not in kinds(h) and h["ready"] is True
    assert c.post(f"/scenarios/{d['id']}/submit").status_code == 200
