from types import SimpleNamespace

import pytest
from conftest import APP, OWNER, make_client

from fairstudio.agent.llm import BasisItem, Suggestion
from fairstudio.api import _input_suggestion_rows

BASE = dict(name="Phishing attack", description="staff credential theft", tef=[8, 24, 52], vuln=[0.12, 0.31, 0.58],
            primary=[30e6, 80e6, 250e6], secondary=[7.5e6, 12e6, 34e6])


def test_suggestion_rows_carry_basis_gap_and_method():
    out = SimpleNamespace(suggestions=[
        Suggestion(kind="input_range", target="SCN-01.tef", value=[6, 18, 40], confidence="medium",
                   basis=[BasisItem("your_data", "Sign-in logs 2024", "counted failures", "", "")],
                   gaps=["No vendor numbers"]),
        Suggestion(kind="input_range", target="SCN-01.vuln", value=[0.1, 0.2], confidence="high"),  # not a range of three
    ])
    rows = _input_suggestion_rows({"id": "x", "code": "SCN-01"}, out,
                                  [{"id": 9, "tool": "fair.propose_value",
                                    "args": {"factor": "vuln", "value": [0.1, 0.2, 0.3], "confidence": "low"}}])
    assert [r["factor"] for r in rows] == ["tef", "vuln"]  # page order, one row per factor
    assert rows[0]["sources"][0]["reference"] == "Sign-in logs 2024"
    assert rows[0]["gap"] == "No vendor numbers" and rows[0]["method"] and rows[0]["change_id"] is None
    assert rows[1]["change_id"] == 9 and rows[1]["confidence"] == "low"


@pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
def test_accept_and_reject_changes_origin(world):
    c = world.signed_in()
    s = c.post("/scenarios", json={**BASE, "controls": []}).json()
    assert c.get(f"/scenarios/{s['id']}/suggestions").json() == []
    org = world.q("SELECT id FROM organisations WHERE name = %s", world.org_a)[0]["id"]
    world.x("SELECT set_config('app.org_id', %s, false)", str(org))
    world.x("""INSERT INTO ai_suggestions (org_id, scenario_id, version, factor, min_v, likely_v, max_v, confidence,
                                           sources, gap, method)
               VALUES (%s, %s, 1, 'tef', 6, 18, 40, 'medium', '[]'::jsonb, '', 'test method')""", org, s["id"])
    rows = c.get(f"/scenarios/{s['id']}/suggestions").json()
    assert len(rows) == 1 and rows[0]["factor"] == "tef" and rows[0]["method"] == "test method"
    assert c.post(f"/ai/suggestions/{rows[0]['id']}/accept").status_code == 200
    assert c.post(f"/ai/suggestions/{rows[0]['id']}/accept").status_code == 409  # decided once only

    d = c.get(f"/scenarios/{s['id']}").json()
    assert d["tef"] == [6, 18, 40] and d["origin"]["tef"] == "ai_accepted" and d["confidence"]["tef"] == "medium"
    assert d["origin"]["vuln"] == "analyst"  # the other factors were not touched

    # A later save that changes another factor keeps the accepted origin on tef.
    body = {k: d[k] for k in ("name", "description", "tef", "vuln", "primary", "secondary")}
    body.update(primary=[31e6, 81e6, 251e6], controls=[], version=d["version"])
    after = c.put(f"/scenarios/{s['id']}", json=body).json()
    assert after["origin"]["tef"] == "ai_accepted" and after["origin"]["primary"] == "analyst"

    world.x("""INSERT INTO ai_suggestions (org_id, scenario_id, version, factor, min_v, likely_v, max_v, confidence,
                                           sources, gap, method)
               VALUES (%s, %s, %s, 'vuln', 0.1, 0.2, 0.3, 'low', '[]'::jsonb, 'no data', 'test method')""",
            org, s["id"], after["version"])
    low = [r for r in c.get(f"/scenarios/{s['id']}/suggestions").json() if r["factor"] == "vuln"][0]
    assert low["gap"] == "no data" and low["confidence"] == "low"
    assert c.post(f"/ai/suggestions/{low['id']}/reject").status_code == 200
    unchanged = c.get(f"/scenarios/{s['id']}").json()
    assert unchanged["vuln"] == d["vuln"] and unchanged["origin"]["vuln"] == "analyst"

    viewer = world.member(c, "vw", "viewer")
    assert viewer.post(f"/ai/suggestions/{low['id']}/accept").status_code in (403, 409)
    assert make_client().get(f"/scenarios/{s['id']}/suggestions").status_code == 401


@pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
def test_accepting_the_same_range_still_changes_the_origin(world):
    """The AI may suggest exactly what is already there. Accepting it must still mark the value as accepted."""
    c = world.signed_in()
    s = c.post("/scenarios", json={**BASE, "controls": []}).json()
    org = world.q("SELECT id FROM organisations WHERE name = %s", world.org_a)[0]["id"]
    world.x("SELECT set_config('app.org_id', %s, false)", str(org))
    world.x("""INSERT INTO ai_suggestions (org_id, scenario_id, version, factor, min_v, likely_v, max_v, confidence,
                                           sources, gap, method)
               VALUES (%s, %s, 1, 'tef', 8, 24, 52, 'high', '[]'::jsonb, 'none found', 'test method')""", org, s["id"])
    before = c.get(f"/scenarios/{s['id']}").json()
    assert before["tef"] == [8, 24, 52] and before["origin"]["tef"] == "analyst" and before["version"] == 1

    rows = c.get(f"/scenarios/{s['id']}/suggestions").json()
    assert c.post(f"/ai/suggestions/{rows[0]['id']}/accept").status_code == 200

    after = c.get(f"/scenarios/{s['id']}").json()
    assert after["tef"] == [8, 24, 52]
    assert after["origin"]["tef"] == "ai_accepted" and after["confidence"]["tef"] == "high"
    assert after["version"] == 1  # the numbers did not change, so no new version is made
    assert after["origin"]["vuln"] == "analyst"  # the other factors stay as they were
    seen = {r["type"] for r in world.q("SELECT type FROM audit_log WHERE org_id = %s", org)}
    assert "input_origin_changed" in seen
