import pytest
from conftest import APP, OWNER

from fairstudio.store import FACTORS, RISK_DEFAULTS, _overlap_scenario, _risk_range, health_checks

BASE = dict(name="Phishing attack", description="staff credential theft", tef=[8, 24, 52], vuln=[0.12, 0.31, 0.58],
            primary=[30e6, 80e6, 250e6], secondary=[7.5e6, 12e6, 34e6])


def detail(origin="analyst", controls=None):
    controls = controls if controls is not None else [
        {"control_id": "c1", "status": "implemented"}, {"control_id": "c2", "status": "implemented"}]
    return {"origin": {k: origin for k in FACTORS}, "controls": controls, "primary": [30e6, 80e6, 250e6]}


def test_unreviewed_ai_values_are_a_fix_and_block_ready():
    checks = health_checks(detail(origin="ai_unreviewed"), 2, {"c1": 1e6, "c2": 2e6}, None)
    fix = [c for c in checks if c["status"] == "fix"]
    assert len(fix) == 1 and fix[0]["key"] == "ai_values" and fix[0]["action"] == "review"
    assert not all(c["status"] != "fix" for c in checks)


def test_a_clean_scenario_has_no_fix_items():
    checks = health_checks(detail(), 2, {"c1": 1e6, "c2": 2e6}, None)
    assert [c["key"] for c in checks if c["status"] == "fix"] == []
    assert all(c["status"] != "fix" for c in checks)
    assert {c["status"] for c in checks} <= {"warn", "ok"}


def test_a_scenario_with_no_controls_warns_but_has_no_impossible_fix():
    checks = health_checks(detail(controls=[]), 0, {}, None)
    assert [c["key"] for c in checks if c["status"] == "fix"] == []  # no control link means no source can be attached
    kinds = {c["key"]: c["status"] for c in checks}
    assert kinds["controls"] == "warn" and "evidence" not in kinds


def test_controls_without_a_source_are_a_fix():
    checks = health_checks(detail(), 0, {"c1": 1e6, "c2": 2e6}, None)
    assert [c["key"] for c in checks if c["status"] == "fix"] == ["evidence"]


def test_double_counting_and_costs_are_warnings():
    checks = health_checks(detail(), 3, {"c1": None, "c2": None}, "SCN-04")
    kinds = {c["key"]: c["status"] for c in checks}
    assert kinds["double_count"] == "warn" and kinds["cost"] == "warn"


def test_overlap_uses_shared_words_and_risk_ranges_fall_back():
    register = [{"id": "s1", "code": "SCN-01", "name": "Phishing attack on staff"}]
    assert _overlap_scenario("Phishing attack on staff logins", register)["code"] == "SCN-01"
    assert _overlap_scenario("Ransomware at the data centre", register) is None
    assert _risk_range([1, 2, 3], RISK_DEFAULTS["tef"]) == [1.0, 2.0, 3.0]
    assert _risk_range([3, 2, 1], RISK_DEFAULTS["tef"]) == RISK_DEFAULTS["tef"]  # not in order
    assert _risk_range([0.1, 0.2], RISK_DEFAULTS["vuln"]) == RISK_DEFAULTS["vuln"]  # not three numbers


@pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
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
    assert c.post(f"/risk-candidates/{cand['id']}/draft").status_code == 409
    assert c.post(f"/scenarios/{d['id']}/submit").status_code == 409  # unreviewed AI values block submit

    # A person accepts each AI value without changing the numbers. Then submit works.
    for k in FACTORS:
        assert c.post(f"/scenarios/{d['id']}/factors/{k}/accept").status_code == 200
    after = c.get(f"/scenarios/{d['id']}").json()
    assert after["origin"] == {k: "ai_accepted" for k in FACTORS} and after["version"] == d["version"]
    assert c.get(f"/scenarios/{d['id']}/health").json()["ready"] is True
    assert c.post(f"/scenarios/{d['id']}/submit").status_code == 200
