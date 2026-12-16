import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from conftest import OWNER, needs_db
from fairstudio.migrate import apply

pytestmark = needs_db
MIGRATIONS = Path(os.environ.get("MIGRATIONS_DIR", "db/migrations"))


def url_for(db: str) -> str:
    p = urlsplit(OWNER)
    return urlunsplit(p._replace(path="/" + db))


@pytest.fixture()
def scratch():
    name = "mig_" + uuid.uuid4().hex[:8]
    with psycopg.connect(OWNER, autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}"')
    try:
        yield name
    finally:
        with psycopg.connect(OWNER, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def tables(url):
    with psycopg.connect(url) as c:
        return {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()}


def test_fresh_database_gets_everything_once(scratch):
    url = url_for(scratch)
    assert apply(url, MIGRATIONS) == ["001_initial", "002_auth", "003_scenarios", "004_ai_changes", "005_context", "006_ai_suggestions",
                                      "007_control_effects", "008_risk_candidates", "009_imports", "010_risk_assessments",
                                      "011_risk_assessment_note", "012_risk_projects", "013_project_items", "014_platform_owner"]
    assert {"organisations", "users", "sessions", "auth_events", "scenarios", "schema_migrations"} <= tables(url)
    assert apply(url, MIGRATIONS) == []  # nothing to do the second time


def test_database_made_before_migrations_existed_is_baselined_not_rebuilt(scratch):
    url = url_for(scratch)
    with psycopg.connect(url, autocommit=True) as c:
        c.execute((MIGRATIONS / "001_initial.sql").read_text())   # how the earlier version created it
    assert apply(url, MIGRATIONS) == ["002_auth", "003_scenarios", "004_ai_changes", "005_context", "006_ai_suggestions",
                                      "007_control_effects", "008_risk_candidates", "009_imports", "010_risk_assessments",
                                      "011_risk_assessment_note", "012_risk_projects", "013_project_items", "014_platform_owner"]
    with psycopg.connect(url) as c:
        assert [r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY 1").fetchall()] == [
            "001_initial", "002_auth", "003_scenarios", "004_ai_changes", "005_context", "006_ai_suggestions",
            "007_control_effects", "008_risk_candidates", "009_imports", "010_risk_assessments",
            "011_risk_assessment_note", "012_risk_projects", "013_project_items", "014_platform_owner"]


def test_a_failing_migration_changes_nothing(scratch, tmp_path):
    url = url_for(scratch)
    (tmp_path / "001_a.sql").write_text("CREATE TABLE ok_table (id int);")
    (tmp_path / "002_b.sql").write_text("CREATE TABLE half_done (id int); SELECT broken_function();")
    with pytest.raises(psycopg.Error):
        apply(url, tmp_path)
    t = tables(url)
    assert "ok_table" in t and "half_done" not in t
    with psycopg.connect(url) as c:
        assert [r[0] for r in c.execute("SELECT version FROM schema_migrations").fetchall()] == ["001_a"]


def test_upgrading_a_database_that_already_has_data_keeps_it(scratch, tmp_path):
    """Version 002 had controls without effects or status; 003 must fill the gaps, not fail."""
    url = url_for(scratch)
    for name in ("001_initial.sql", "002_auth.sql"):
        (tmp_path / name).write_text((MIGRATIONS / name).read_text())
    assert apply(url, tmp_path) == ["001_initial", "002_auth"]
    with psycopg.connect(url, autocommit=True) as c:
        org = c.execute("INSERT INTO organisations (name) VALUES ('Old Org') RETURNING id").fetchone()[0]
        ctl = c.execute("INSERT INTO controls (org_id, code, name) VALUES (%s, 'CTRL-1', 'Old control') RETURNING id", (org,)).fetchone()[0]
        scn = c.execute("INSERT INTO scenarios (org_id, code, name) VALUES (%s, 'SCN-1', 'Old scenario') RETURNING id", (org,)).fetchone()[0]
        c.execute("INSERT INTO scenario_controls (org_id, scenario_id, control_id) VALUES (%s, %s, %s)", (org, scn, ctl))
    assert apply(url, MIGRATIONS) == ["003_scenarios", "004_ai_changes", "005_context", "006_ai_suggestions",
                                      "007_control_effects", "008_risk_candidates", "009_imports", "010_risk_assessments",
                                      "011_risk_assessment_note", "012_risk_projects", "013_project_items", "014_platform_owner"]
    with psycopg.connect(url) as c:
        r = c.execute("SELECT status, tef_red, vuln_red, lm_red, archived, coverage FROM controls WHERE code = 'CTRL-1'").fetchone()
        assert r == ("not_implemented", 0, 0, 0, False, None)
        assert c.execute("SELECT version, tef_red FROM scenario_controls").fetchone() == (1, None)     # existing link becomes version 1, library effect
        assert c.execute("SELECT created_at IS NOT NULL, description FROM scenarios").fetchone() == (True, "")
