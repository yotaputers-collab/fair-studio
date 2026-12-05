import json
import pytest
from conftest import make_client
from fairstudio import auth
from fairstudio.api import app

SCN = json.load(open("examples/scn_01.json"))
client = make_client()


@pytest.fixture(autouse=True)
def signed_in_analyst(monkeypatch):
    """Skip real sign-in here: these tests are about the simulation endpoint itself."""
    fake = auth.Ctx(None, "u1", "a@example.test", "A", "o1", "Org", "analyst", False, "t")  # type: ignore[arg-type]
    app.dependency_overrides[auth.require_analyst] = lambda: fake
    app.dependency_overrides[auth.get_ctx] = lambda: fake
    yield
    app.dependency_overrides.clear()


def body(**kw):
    return {"scenario": SCN, "n": 2000, "seed": 5, **kw}


def test_health_is_open():
    assert client.get("/health").json()["status"] == "ok"


def test_simulate_is_reproducible_and_defaults_to_triangular():
    a = client.post("/simulate", json=body()).json()
    b = client.post("/simulate", json=body()).json()
    assert a["results"] == b["results"] and a["distribution"] == "triangular"
    r = a["results"]
    assert r["inherent"]["mean"] > r["current"]["mean"] > r["proposed"]["mean"]
    assert len(a["exceedance_current"]) == 40 and set(a["sensitivity_current"]) == {"tef", "vuln", "primary", "secondary"}


def test_appetite_and_random_seed_are_returned():
    r = client.post("/simulate", json={"scenario": SCN, "n": 500, "appetite": 5e7}).json()
    assert "prob_exceed_appetite" in r["results"]["current"] and isinstance(r["seed"], int)


@pytest.mark.parametrize("patch", [{"n": 10**7}, {"n": 5}, {"dist": "bogus"}, {"seed": -1}, {"appetite": -5}])
def test_invalid_options_rejected(patch):
    assert client.post("/simulate", json=body(**patch)).status_code == 422


def test_invalid_scenario_rejected():
    for bad in (dict(SCN, tef=[9, 1, 5]), dict(SCN, vuln=[0.1, 0.5, 1.5]), dict(SCN, tef=[1, 2])):
        assert client.post("/simulate", json={"scenario": bad}).status_code == 422


def test_skills_listed():
    names = {s["name"] for s in client.get("/skills").json()}
    assert {"fair-quantification", "evidence-research"} <= names


def test_health_db_not_configured(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert client.get("/health/db").status_code == 503
