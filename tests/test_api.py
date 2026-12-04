import json, os
import pytest
from fastapi.testclient import TestClient
from fairstudio.api import app

client = TestClient(app)
KEY = {"X-API-Key": "test-key"}
SCN = json.load(open("examples/scn_01.json"))


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SKILLS_DIR", "skills")


def body(**kw):
    return {"scenario": SCN, "n": 2000, "seed": 5, **kw}


def test_health_is_open():
    assert client.get("/health").json()["status"] == "ok"


def test_protected_endpoints_need_the_key(monkeypatch):
    assert client.post("/simulate", json=body()).status_code == 401
    assert client.post("/simulate", json=body(), headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/skills").status_code == 401
    monkeypatch.delenv("API_KEY")
    assert client.post("/simulate", json=body(), headers=KEY).status_code == 503  # refuses to run unprotected


def test_simulate_is_reproducible_and_defaults_to_triangular():
    a = client.post("/simulate", json=body(), headers=KEY).json()
    b = client.post("/simulate", json=body(), headers=KEY).json()
    assert a["results"] == b["results"] and a["distribution"] == "triangular"
    r = a["results"]
    assert r["inherent"]["mean"] > r["current"]["mean"] > r["proposed"]["mean"]
    assert len(a["exceedance_current"]) == 40 and set(a["sensitivity_current"]) == {"tef", "vuln", "primary", "secondary"}


def test_appetite_and_random_seed_are_returned():
    r = client.post("/simulate", json={"scenario": SCN, "n": 500, "appetite": 5e7}, headers=KEY).json()
    assert "prob_exceed_appetite" in r["results"]["current"] and isinstance(r["seed"], int)


@pytest.mark.parametrize("patch", [{"n": 10**7}, {"n": 5}, {"dist": "bogus"}, {"seed": -1}, {"appetite": -5}])
def test_invalid_options_rejected(patch):
    assert client.post("/simulate", json=body(**patch), headers=KEY).status_code == 422


def test_invalid_scenario_rejected():
    bad = dict(SCN, tef=[9, 1, 5])          # min > likely
    assert client.post("/simulate", json={"scenario": bad}, headers=KEY).status_code == 422
    bad = dict(SCN, vuln=[0.1, 0.5, 1.5])   # vulnerability above 1
    assert client.post("/simulate", json={"scenario": bad}, headers=KEY).status_code == 422
    bad = dict(SCN, tef=[1, 2])
    assert client.post("/simulate", json={"scenario": bad}, headers=KEY).status_code == 422


def test_skills_listed():
    names = {s["name"] for s in client.get("/skills", headers=KEY).json()}
    assert {"fair-quantification", "evidence-research"} <= names


def test_db_health_not_configured_then_ok_if_available(monkeypatch):
    assert client.get("/health/db").status_code == 503
    url = os.environ.get("TEST_DB_APP_URL")
    if url:
        monkeypatch.setenv("DATABASE_URL", url)
        assert client.get("/health/db").status_code == 200
        monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:x@127.0.0.1:1/none")
        r = client.get("/health/db")
        assert r.status_code == 503 and "nobody" not in r.text
