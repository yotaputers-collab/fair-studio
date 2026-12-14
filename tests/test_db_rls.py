"""Row-level security tests. Need a real Postgres built from db/schema.sql + db/init/02_roles.sh.
Set TEST_DB_OWNER_URL (owner/superuser) and TEST_DB_APP_URL (the application role) to run; skipped otherwise."""
import os
import pytest

psycopg = pytest.importorskip("psycopg")
OWNER, APP = os.environ.get("TEST_DB_OWNER_URL"), os.environ.get("TEST_DB_APP_URL")
pytestmark = pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")


@pytest.fixture()
def orgs():
    with psycopg.connect(OWNER, autocommit=True) as o:
        a = o.execute("INSERT INTO organisations(name) VALUES ('rls-test-A') RETURNING id").fetchone()[0]
        b = o.execute("INSERT INTO organisations(name) VALUES ('rls-test-B') RETURNING id").fetchone()[0]
        projects = {}
        for org, code in ((a, "A-1"), (b, "B-1")):
            # Scenarios and controls live inside a project, so make one per organisation.
            pid = o.execute("INSERT INTO risk_projects(org_id, name, year, risk_score) VALUES (%s, 'RLS project', 2026, 0) RETURNING id", (org,)).fetchone()[0]
            projects[str(org)] = pid
            o.execute("INSERT INTO scenarios(org_id, project_id, code, name) VALUES (%s, %s, %s, 'x')", (org, pid, code))
        yield str(a), str(b), projects
        o.execute("DELETE FROM audit_log WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM risk_candidates WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM scenario_control_evidence WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM control_suggestions WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM evidence WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM controls WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM scenarios WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM risk_projects WHERE org_id IN (%s, %s)", (a, b))
        o.execute("DELETE FROM organisations WHERE id IN (%s, %s)", (a, b))


def codes(cur):
    return sorted(r[0] for r in cur.execute("SELECT code FROM scenarios WHERE code IN ('A-1','B-1')").fetchall())


def test_no_org_set_sees_nothing(orgs):
    with psycopg.connect(APP) as c:
        assert codes(c) == []


def test_each_org_sees_only_its_own_rows(orgs):
    a, b, _ = orgs
    with psycopg.connect(APP) as c:
        c.execute("SELECT set_config('app.org_id', %s, true)", (a,))
        assert codes(c) == ["A-1"]
        c.rollback()
        c.execute("SELECT set_config('app.org_id', %s, true)", (b,))
        assert codes(c) == ["B-1"]


def test_cannot_write_into_another_org(orgs):
    a, b, projects = orgs
    with psycopg.connect(APP) as c:
        c.execute("SELECT set_config('app.org_id', %s, true)", (a,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO scenarios(org_id, project_id, code, name) VALUES (%s, %s, 'EVIL', 'x')", (b, projects[b]))
        c.rollback()
        c.execute("SELECT set_config('app.org_id', %s, true)", (a,))
        assert c.execute("UPDATE scenarios SET name='hacked' WHERE org_id = %s", (b,)).rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # child tables are protected too
            c.rollback(); c.execute("SELECT set_config('app.org_id', %s, true)", (a,))
            c.execute("INSERT INTO assets(org_id, name) VALUES (%s, 'x')", (b,))


def test_audit_log_is_append_only_for_the_app_role(orgs):
    a, _, _ = orgs
    with psycopg.connect(APP) as c:
        c.execute("SELECT set_config('app.org_id', %s, true)", (a,))
        c.execute("INSERT INTO audit_log(org_id, type) VALUES (%s, 'test')", (a,))
        assert c.execute("SELECT count(*) FROM audit_log WHERE type='test'").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE audit_log SET type='edited'")
        c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM audit_log")


def test_new_tables_are_tenant_scoped(orgs):
    """The tables added in migrations 007 and 008 use the same tenant rule as the older tables."""
    a, b, projects = orgs
    with psycopg.connect(OWNER) as o:
        scn = o.execute("SELECT id FROM scenarios WHERE org_id = %s", (a,)).fetchone()[0]
        ctl = o.execute("INSERT INTO controls(org_id, project_id, code, name) VALUES (%s, %s, 'RLS-C', 'x') RETURNING id", (a, projects[a])).fetchone()[0]
        ev = o.execute("INSERT INTO evidence(org_id, title) VALUES (%s, 'RLS source') RETURNING id", (a,)).fetchone()[0]
        o.execute("INSERT INTO scenario_control_evidence(org_id, scenario_id, control_id, evidence_id) VALUES (%s, %s, %s, %s)", (a, scn, ctl, ev))
        o.execute("""INSERT INTO control_suggestions(org_id, scenario_id, version, control_id, tef_red, vuln_red, lm_red)
                    VALUES (%s, %s, 1, %s, 0.1, 0.2, 0.3)""", (a, scn, ctl))
        o.execute("INSERT INTO risk_candidates(org_id, name) VALUES (%s, 'RLS risk')", (a,))
    with psycopg.connect(APP) as c:
        for org, expected in ((a, 1), (b, 0)):
            c.rollback()
            c.execute("SELECT set_config('app.org_id', %s, true)", (org,))
            for table in ("scenario_control_evidence", "control_suggestions", "risk_candidates"):
                assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == expected, table


def test_app_role_is_not_privileged():
    with psycopg.connect(APP) as c:
        sup, bypass = c.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()
        assert not sup and not bypass
