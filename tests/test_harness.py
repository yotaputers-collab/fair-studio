import pytest
from fairstudio.agent.harness import Actor, Harness
from fairstudio.agent.llm import BasisItem, Say, ScriptedLLM, Suggestion, ToolCall
from fairstudio.agent.builtin import default_registry
from fairstudio.agent.skills import load_skills, parse_skill_md
from fairstudio.cli import load
import json

SKILLS = load_skills("skills")
ANALYST = Actor("u1", "orgA", "analyst")
VIEWER = Actor("u2", "orgA", "viewer")
OTHER_ORG = Actor("u3", "orgB", "analyst")
SCN = json.load(open("examples/scn_01.json"))


def make(script, enabled=None):
    applied = []
    reg = default_registry(lambda actor, **kw: applied.append(kw) or kw)
    h = Harness(SKILLS, reg, ScriptedLLM(script), enabled or {"orgA": {"fair-quantification"}, "orgB": {"context-asset-insights"}})
    return h, applied


def good_suggestion():
    return Suggestion("input_range", "SCN-01.vuln", [0.12, 0.31, 0.58], "medium",
                      [BasisItem("public", "Proofpoint State of the Phish 2024", url="https://example.org/report", retrieved_at="2026-12-03")], ["no internal phishing results"])


def test_skill_files_load():
    assert {"fair-quantification", "context-asset-insights", "evidence-research"} <= set(SKILLS)
    with pytest.raises(ValueError): parse_skill_md("no header")


def test_read_tool_runs_and_is_logged():
    h, _ = make([[ToolCall("fair.simulate", {"scenario": SCN, "n": 200, "seed": 1})], [Say("ok")]])
    r = h.run(ANALYST, "simulate")
    assert r.messages == ["ok"] and not r.denied
    assert any(e["type"] == "tool_run" for e in h.audit)


def test_tool_from_disabled_skill_is_denied():
    # orgB only has context-asset-insights, which does not list fair.propose_value
    h, applied = make([[ToolCall("fair.propose_value", {"target": "x"}), Say("x")]])
    r = h.run(OTHER_ORG, "change it")
    assert r.denied and not r.pending and applied == []


def test_write_is_queued_until_a_person_approves():
    h, applied = make([[ToolCall("fair.propose_value", {"target": "SCN-01.vuln", "value": [0.1, 0.3, 0.5]}), Say("proposed")]])
    r = h.run(ANALYST, "set vulnerability")
    assert len(r.pending) == 1 and applied == []
    ch = h.decide(ANALYST, r.pending[0].id, approve=True)
    assert ch.status == "approved" and len(applied) == 1


def test_viewer_cannot_propose_or_approve_and_other_orgs_cannot_see_changes():
    h, _ = make([[ToolCall("fair.propose_value", {"t": 1}), Say("x")], [ToolCall("fair.propose_value", {"t": 2}), Say("y")]])
    assert h.run(VIEWER, "change").denied
    r = h.run(ANALYST, "change")
    with pytest.raises(PermissionError): h.decide(VIEWER, r.pending[0].id, True)
    with pytest.raises(PermissionError): h.decide(OTHER_ORG, r.pending[0].id, True)


def test_rejected_change_does_not_run():
    h, applied = make([[ToolCall("fair.propose_value", {"t": 1}), Say("x")]])
    r = h.run(ANALYST, "change")
    assert h.decide(ANALYST, r.pending[0].id, approve=False).status == "rejected" and applied == []
    with pytest.raises(ValueError): h.decide(ANALYST, r.pending[0].id, True)


def test_suggestion_without_basis_is_rejected():
    bad = Suggestion("input_range", "SCN-01.vuln", [0.1, 0.3, 0.5], "high", basis=[])
    bad2 = Suggestion("input_range", "SCN-01.vuln", [0.1, 0.3, 0.5], "high", [BasisItem("blog", "")])
    h, _ = make([[bad, bad2, good_suggestion(), Say("done")]])
    r = h.run(ANALYST, "suggest")
    assert len(r.rejected) == 2 and len(r.suggestions) == 1
