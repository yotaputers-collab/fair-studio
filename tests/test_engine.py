import os
import numpy as np
import pytest
from fairstudio.engine import *
from fairstudio.cli import load

WORKBOOK = os.environ.get("FAIR_WORKBOOK", "/mnt/user-data/uploads/Static_Mortgage_Bank_Cyber_Risk_Framework_Calculation.xlsx")
S = load("examples/scn_01.json")


def test_combined_reductions_match_workbook():
    assert reductions_for(S.controls, "current") == pytest.approx((0.325, 0.4, 0.4))
    assert reductions_for(S.controls, "proposed") == pytest.approx((0.703, 0.8848, 0.46))
    assert reductions_for(S.controls, "inherent") == (0.0, 0.0, 0.0)


def test_whatif_adds_to_implemented():
    t, v, l = reductions_for(S.controls, ["CTRL-003"])
    assert v == pytest.approx(1 - 0.75 * 0.8 * 0.3)  # training + IR plan + MFA


def test_golden_rows_from_workbook():
    # iteration rows copied verbatim from SCN_01
    rows = [(45.016281257283886, 0.21101534575191044, 94654026.84404947, 17429638.981171772, 258721342.19801322),
            (21.775108128597374, 0.41167126481539706, 122708313.43150425, 24073059.784869365, 319733464.86709136)]
    d = Draws(*(np.array([r[i] for r in rows]) for i in range(4)))
    assert annual_losses(d, 0.325, 0.4, 0.4) == pytest.approx([r[4] for r in rows], rel=1e-12)


@pytest.mark.skipif(not os.path.exists(WORKBOOK), reason="workbook not available")
def test_reproduces_workbook_summary_from_its_own_samples():
    import openpyxl
    ws = openpyxl.load_workbook(WORKBOOK, data_only=True)["SCN_01"]
    a = np.array([[ws.cell(r, c).value for c in (2, 3, 7, 8)] for r in range(37, 1038)], dtype=float)
    d = Draws(a[:, 0], a[:, 1], a[:, 2], a[:, 3])
    cur = Result(annual_losses(d, 0.325, 0.4, 0.4))
    inh = Result(annual_losses(d))
    assert cur.mean == pytest.approx(float(ws["H4"].value), rel=1e-9)
    assert cur.p90 == pytest.approx(float(ws["H6"].value), rel=1e-9)
    assert cur.p95 == pytest.approx(float(ws["H7"].value), rel=1e-9)
    assert cur.max == pytest.approx(float(ws["H5"].value), rel=1e-9)


@pytest.mark.skipif(not os.path.exists(WORKBOOK), reason="workbook not available")
def test_old_workbook_without_controls_was_a_single_iteration():
    """Resolved: the sheet's 'Without Controls' (H10) is =(B37*C37)*(I37), ONE random iteration, not an average."""
    import openpyxl
    ws = openpyxl.load_workbook(WORKBOOK, data_only=True)["SCN_01"]
    assert ws["H10"].value == pytest.approx(ws["B37"].value * ws["C37"].value * ws["I37"].value, rel=1e-12)


V2 = os.environ.get("FAIR_WORKBOOK_V2", "/mnt/user-data/uploads/Mortgage_Bank_Cyber_Risk_Framework_-V2_-_Copy.xlsx")


@pytest.mark.skipif(not os.path.exists(V2), reason="V2 workbook not available")
@pytest.mark.parametrize("sheet", ["SCN_01", "SCN_02", "SCN_03", "SCN_04"])
def test_v2_workbook_all_scenarios_reproduce(sheet):
    import openpyxl
    ws = openpyxl.load_workbook(V2, data_only=True)[sheet]
    hdr = next(r for r in range(30, 45) if ws.cell(r, 1).value == "Iter")
    rows = [r for r in range(hdr + 1, ws.max_row + 1) if isinstance(ws.cell(r, 11).value, (int, float))]
    ctrls = [Control.from_status(ws.cell(r, 1).value, str(ws.cell(r, 2).value), *(ws.cell(r, c).value for c in (3, 4, 5)), ws.cell(r, 6).value)
             for r in range(24, 30) if str(ws.cell(r, 1).value).startswith("CTRL")]
    red = reductions_for(ctrls, "current")
    cached = [ws.cell(r, 2).value for r in range((33 if sheet == "SCN_04" else 31), (36 if sheet == "SCN_04" else 34))]
    assert red == pytest.approx(cached)
    a = np.array([[ws.cell(r, c).value for c in (2, 3, 7, 8)] for r in rows], dtype=float)
    res = Result(annual_losses(Draws(a[:, 0], a[:, 1], a[:, 2], a[:, 3]), *red))
    assert res.mean == pytest.approx(ws["H4"].value, rel=1e-9)
    assert res.p90 == pytest.approx(ws["H6"].value, rel=1e-9)
    assert res.max == pytest.approx(ws["H5"].value, rel=1e-9)
    if sheet != "SCN_04":  # SCN_04's H7 starts one row lower than its other summary formulas (K40 vs K39); same data here
        assert res.p95 == pytest.approx(ws["H7"].value, rel=1e-9)


def analytic_mean(s, dist, tr=0.325, vr=0.4, lr=0.4):
    def mu(r): return ((r.min + r.max) / 2 if dist == "uniform" else (r.min + r.likely + r.max) / 3 if dist == "triangular"
                       else (r.min + 4 * r.likely + r.max) / 6)
    return mu(s.tef) * (1 - tr) * mu(s.vuln) * (1 - vr) * (mu(s.primary) + mu(s.secondary)) * (1 - lr)


@pytest.mark.parametrize("dist", ["uniform", "triangular", "pert"])
def test_simulation_converges_to_analytic_mean(dist):
    r = simulate(S, 400_000, seed=7, dist=dist, cases=["current"])["current"]
    assert r.mean == pytest.approx(analytic_mean(S, dist), rel=0.01)


def test_distribution_choice_matters():
    """The workbook samples uniformly (ignoring 'most likely'). The intended triangular distribution uses it: about 23% lower here."""
    assert analytic_mean(S, "triangular") < 0.8 * analytic_mean(S, "uniform")
    assert analytic_mean(S, "pert") < analytic_mean(S, "triangular")


def test_default_distribution_is_triangular():
    a = simulate(S, 3000, seed=3)["current"].mean
    b = simulate(S, 3000, seed=3, dist="triangular")["current"].mean
    assert a == b


def test_same_seed_same_result_and_controls_reduce_risk():
    a = simulate(S, 5000, seed=1); b = simulate(S, 5000, seed=1)
    assert a["current"].mean == b["current"].mean
    assert a["inherent"].mean > a["current"].mean > a["proposed"].mean


def test_validation():
    with pytest.raises(ValueError): Range3(5, 1, 9)
    with pytest.raises(ValueError): combine_reductions([1.2])


def test_proposed_counts_partial_controls_at_full_effect():
    partial = Control("C1", "x", vuln_red=0.4, implemented=True, coverage=0.5)
    other = Control("C2", "y", vuln_red=0.5)
    assert reductions_for([partial, other], "current")[1] == pytest.approx(0.2)            # half of 0.4
    assert reductions_for([partial, other], "proposed")[1] == pytest.approx(1 - 0.6 * 0.5)  # full 0.4 and 0.5
    assert reductions_for([partial, other], ["C2"])[1] == pytest.approx(1 - 0.8 * 0.5)      # partial stays half, C2 full
