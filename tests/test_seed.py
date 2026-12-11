"""The demo data must be valid without a database, so a seed run cannot fail on bad numbers."""
from fairstudio import seed, simcore


def test_demo_shape() -> None:
    assert len(seed.SCENARIOS) == 4
    assert len(seed.CONTROLS) == 20
    assert seed.APPETITE == 50_000_000
    codes = [c[0] for c in seed.CONTROLS]
    assert len(codes) == len(set(codes))
    for s in seed.SCENARIOS:
        assert set(s["controls"]) <= set(codes)
        for k in ("tef", "vuln", "primary", "secondary"):
            lo, mid, hi = s[k]
            assert 0 <= lo <= mid <= hi


def test_demo_scenarios_are_valid_engine_inputs() -> None:
    for s in seed.SCENARIOS:
        eng = {"id": s["code"], "name": s["name"], **{k: s[k] for k in ("tef", "vuln", "primary", "secondary")}, "controls": []}
        out = simcore.to_engine(eng)
        assert out.name == s["name"]


def test_demo_control_effects_in_range() -> None:
    for code, _name, _desc, status, tef, vuln, lm, coverage, cost in seed.CONTROLS:
        assert status in ("implemented", "partial", "not_implemented"), code
        assert all(0 <= x <= 1 for x in (tef, vuln, lm)), code
        assert coverage is None or 0 <= coverage <= 1, code
        assert cost is None or cost >= 0, code
