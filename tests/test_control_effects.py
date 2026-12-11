from types import SimpleNamespace

import pytest
from conftest import APP, OWNER, make_client

from fairstudio.api import _control_effect_item
from fairstudio.store import controls_level_label

BASE = dict(name="Phishing attack", description="staff credential theft", tef=[8, 24, 52], vuln=[0.12, 0.31, 0.58],
            primary=[30e6, 80e6, 250e6], secondary=[7.5e6, 12e6, 34e6])


def test_controls_level_label_is_plain_and_deterministic():
    assert controls_level_label([]) == ("None", "No controls linked")
    assert controls_level_label([{"status": "implemented"}, {"status": "implemented"}]) == ("Good", "2 of 2 in place")
    assert controls_level_label([{"status": "implemented"}, {"status": "not_implemented"}])[0] == "Fair"
    assert controls_level_label([{"status": "not_implemented"}]) == ("Weak", "0 of 1 in place")


def test_a_control_effect_proposal_becomes_one_suggestion_with_its_gap():
    control = {"id": "c1"}
    proposals = [
        {"id": 4, "tool": "control.propose_change",
         "args": {"control_id": "c1", "tef_red": 0.1, "vuln_red": 0.4, "lm_red": 0.1, "reason": "MFA blocks most logins"}},
        {"id": 5, "tool": "control.propose_change",
         "args": {"control_id": "c2", "tef_red": 0.2, "vuln_red": 0.2, "lm_red": 0.2}},
        {"id": 6, "tool": "control.propose_change",
         "args": {"control_id": "c1", "tef_red": 2, "vuln_red": 0.2, "lm_red": 0.2}},  # out of range
    ]
    row = _control_effect_item(control, proposals)
    assert row is not None
    assert (row["tef"], row["vuln"], row["lm"]) == (0.1, 0.4, 0.1)
    assert row["confidence"] == "low" and row["sources"] == []
    assert "no source" in row["gap"] and "MFA blocks most logins" in row["method"]
    assert _control_effect_item({"id": "c9"}, []) is None


@pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
def test_accepting_a_control_effect_changes_this_scenario_only(world):
    c = world.signed_in()
    ctl = c.post("/controls", json={"code": "CTL-1", "name": "MFA", "status": "implemented",
                                    "tef_red": 0.1, "vuln_red": 0.4, "lm_red": 0.1}).json()
    s = c.post("/scenarios", json={**BASE, "controls": [{"control_id": ctl["id"], "tef_red": None,
                                                         "vuln_red": None, "lm_red": None, "note": ""}]}).json()
    rows = c.get(f"/scenarios/{s['id']}/control-effects").json()
    assert len(rows) == 1 and rows[0]["origin"] == "analyst" and rows[0]["suggestion"] is None
    assert rows[0]["effective"] == {"tef": 0.1, "vuln": 0.4, "lm": 0.1}

    org = world.q("SELECT id FROM organisations WHERE name = %s", world.org_a)[0]["id"]
    world.x("SELECT set_config('app.org_id', %s, false)", str(org))
    world.x("""INSERT INTO control_suggestions (org_id, scenario_id, version, control_id, tef_red, vuln_red, lm_red,
                                                 confidence, sources, gap, method)
               VALUES (%s, %s, 1, %s, 0.2, 0.5, 0.05, 'medium', '[]'::jsonb, 'no vendor numbers', 'test method')""",
            org, s["id"], ctl["id"])
    sugg = c.get(f"/scenarios/{s['id']}/control-effects").json()[0]["suggestion"]
    assert sugg["control_id"] == ctl["id"] and sugg["status"] == "pending" and sugg["gap"] == "no vendor numbers"

    assert c.post(f"/ai/control-effects/{sugg['id']}/accept").status_code == 200
    assert c.post(f"/ai/control-effects/{sugg['id']}/accept").status_code == 409  # decided once only

    after = c.get(f"/scenarios/{s['id']}").json()
    link = after["controls"][0]
    assert link["origin"] == "ai_accepted" and link["effective"] == {"tef": 0.2, "vuln": 0.5, "lm": 0.05}
    assert link["default"] == {"tef": 0.1, "vuln": 0.4, "lm": 0.1}  # the library value did not change
    assert after["version"] == s["version"] + 1
    assert c.get(f"/controls").json()[0]["tef_red"] == 0.1

    viewer = world.member(c, "vw", "viewer")
    assert viewer.post(f"/ai/control-effects/{sugg['id']}/accept").status_code in (403, 409)
    assert make_client().get(f"/scenarios/{s['id']}/control-effects").status_code == 401


@pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
def test_evidence_attaches_to_one_control_link(world):
    c = world.signed_in()
    ctl = c.post("/controls", json={"code": "CTL-2", "name": "Backups"}).json()
    s = c.post("/scenarios", json={**BASE, "controls": [{"control_id": ctl["id"], "tef_red": None,
                                                         "vuln_red": None, "lm_red": None, "note": ""}]}).json()
    org = world.q("SELECT id FROM organisations WHERE name = %s", world.org_a)[0]["id"]
    world.x("SELECT set_config('app.org_id', %s, false)", str(org))
    world.x("INSERT INTO evidence (org_id, title, type) VALUES (%s, 'Backup policy 2026', 'your_data')", org)
    ev = world.q("SELECT id FROM evidence WHERE org_id = %s", str(org))[0]["id"]

    r = c.post(f"/scenarios/{s['id']}/controls/{ctl['id']}/evidence", json={"evidence_id": str(ev)})
    assert r.status_code == 200 and r.json()[0]["title"] == "Backup policy 2026"
    assert c.get(f"/scenarios/{s['id']}").json()["controls"][0]["evidence"][0]["title"] == "Backup policy 2026"
    assert c.delete(f"/scenarios/{s['id']}/controls/{ctl['id']}/evidence/{ev}").json() == []
