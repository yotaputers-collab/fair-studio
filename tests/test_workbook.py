import base64
from io import BytesIO

import pytest
from conftest import APP, OWNER

from fairstudio.workbook import WorkbookError, decode_file, preview_workbook


def sample_bytes(appetite: float = 60_000_000) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    dash = wb.active
    dash.title = "Executive_Dashboard"
    dash.append(["Annual risk appetite", appetite])
    dash.append(["Iterations", 10_000])

    reg = wb.create_sheet("Risk_Register")
    reg.append(["Code", "Risk", "TEF Min", "TEF Likely", "TEF Max"])
    reg.append(["SCN-01", "Phishing attack", 8, 24, 52])

    ctl = wb.create_sheet("Control_Library")
    ctl.append(["Code", "Control Name", "Status", "TEF Reduction", "Vulnerability Reduction",
                "Loss Reduction", "Coverage", "Cost"])
    ctl.append(["CTL-1", "MFA for all staff", "Implemented", 10, 40, 5, None, 1_200_000])

    scn = wb.create_sheet("SCN_01")
    scn.append(["Scenario", "Phishing attack"])
    scn.append(["TEF", 8, 24, 52])
    scn.append(["Vulnerability", 12, 31, 58])          # above 1 means a percentage
    scn.append(["Primary loss", 30_000_000, 80_000_000, 250_000_000])
    scn.append(["Secondary loss", 7_500_000, 12_000_000, 34_000_000])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_reads_settings_controls_and_scenarios():
    preview = preview_workbook(sample_bytes())
    assert preview["settings"]["appetite_annual"] == 60_000_000
    assert preview["settings"]["iterations"] == 10_000
    assert [c["code"] for c in preview["controls"]] == ["CTL-1"]
    c = preview["controls"][0]
    assert c["status"] == "implemented" and c["tef_red"] == 0.1 and c["vuln_red"] == 0.4 and c["lm_red"] == 0.05
    assert c["cost"] == 1_200_000

    assert len(preview["scenarios"]) == 1  # the register row and SCN_01 merge into one
    s = preview["scenarios"][0]
    assert s["code"] == "SCN-01" and s["name"] == "Phishing attack"
    assert s["ranges"]["tef"] == [8, 24, 52]
    assert s["ranges"]["vuln"] == [0.12, 0.31, 0.58]
    assert s["ranges"]["primary"] == [30e6, 80e6, 250e6]
    assert preview["counts"]["ready"] == 1
    assert any(r["status"] == "check" for r in preview["rows"])  # the register lacks three ranges


def test_a_missing_sheet_is_a_check_not_a_crash():
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.title = "Something else"
    buf = BytesIO()
    wb.save(buf)
    preview = preview_workbook(buf.getvalue())
    assert preview["controls"] == [] and preview["scenarios"] == []
    assert any("not found" in r["message"] for r in preview["rows"])


def test_a_bad_file_or_bad_base64_is_rejected():
    with pytest.raises(WorkbookError):
        preview_workbook(b"this is not a workbook")
    with pytest.raises(WorkbookError):
        decode_file("not base64 !!!")


@pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
def test_import_saves_a_preview_then_applies_it_once(world):
    c = world.signed_in()
    b64 = base64.b64encode(sample_bytes()).decode()
    job = c.post("/imports", json={"filename": "demo.xlsx", "content_base64": b64})
    assert job.status_code == 201, job.text
    j = job.json()
    assert j["status"] == "preview" and j["preview"]["counts"]["ready"] == 1
    assert c.patch(f"/imports/{j['id']}", json={"step": 4}).json()["step"] == 4
    assert c.get("/controls").json() == []  # the preview changed nothing

    done = c.post(f"/imports/{j['id']}/import").json()
    assert done["status"] == "imported"
    assert done["report"]["controls_created"] == 1 and done["report"]["scenarios_created"] == 1
    assert c.post(f"/imports/{j['id']}/import").status_code == 409  # applied once only

    assert [x["code"] for x in c.get("/controls").json()] == ["CTL-1"]
    assert [x["code"] for x in c.get("/scenarios").json()] == ["SCN-01"]
    assert c.get("/orgs/current/settings").json()["appetite_annual"] == 60_000_000
