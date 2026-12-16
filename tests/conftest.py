import os
import uuid
from urllib.parse import quote

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from fairstudio import auth
from fairstudio.admin import create_org_admin, create_platform_owner
from fairstudio.api import app

def _db_url(user: str, password: str | None, url: str | None) -> str | None:
    """Use an explicit URL if given, else build one with the password encoded (it may contain @ or :)."""
    if url or not password:
        return url
    host, port = os.environ.get("TEST_DB_HOST", "db"), os.environ.get("TEST_DB_PORT", "5432")
    return f"postgresql://{user}:{quote(password, safe='')}@{host}:{port}/fairstudio"


OWNER = _db_url("fairstudio_owner", os.environ.get("TEST_DB_OWNER_PASSWORD"), os.environ.get("TEST_DB_OWNER_URL"))
APP = _db_url("fairstudio_app", os.environ.get("TEST_DB_APP_PASSWORD"), os.environ.get("TEST_DB_APP_URL"))
needs_db = pytest.mark.skipif(not (OWNER and APP), reason="no test database configured")
PW = "Orchid-Sunrise-4821"


def make_client(header: bool = True) -> TestClient:
    c = TestClient(app)
    if header:
        c.headers["X-Requested-With"] = "fairstudio"
    return c


class World:
    """Throwaway organisations and users for one test, removed afterwards."""
    def __init__(self, owner: psycopg.Connection):
        self.owner, self.tag = owner, uuid.uuid4().hex[:8]
        self.org_a, self.org_b = f"Org A {self.tag}", f"Org B {self.tag}"
        self.admin = f"admin.{self.tag}@example.test"
        self.a = create_org_admin(owner, self.org_a, self.admin, "Admin A", PW)
        self.platform_email = f"platform.{self.tag}@example.test"
        self.platform_id = create_platform_owner(owner, self.platform_email, "Platform Owner", PW)["user_id"]
        self.owner.commit()

    def email(self, label: str) -> str:
        return f"{label}.{self.tag}@example.test"

    def org_b_admin(self, email: str, password: str | None = PW) -> dict:
        out = create_org_admin(self.owner, self.org_b, email, "B", password); self.owner.commit(); return out

    def q(self, sql: str, *params):
        r = self.owner.execute(sql, params).fetchall(); self.owner.commit(); return r

    def x(self, sql: str, *params):
        self.owner.execute(sql, params); self.owner.commit()

    def signed_in(self, email: str | None = None, password: str = PW) -> TestClient:
        c = make_client()
        r = c.post("/auth/login", json={"email": email or self.admin, "password": password})
        assert r.status_code == 200, r.text
        return c

    def platform_client(self, email: str | None = None, password: str = PW) -> TestClient:
        """Sign in as a platform owner on the separate organisation manager."""
        c = make_client()
        r = c.post("/platform/auth/login", json={"email": email or self.platform_email, "password": password})
        assert r.status_code == 200, r.text
        return c

    def member(self, admin_client: TestClient, label: str, role: str) -> TestClient:
        """Add a member through the API, sign them in and complete the forced password change."""
        email, temp = self.email(label), "Temporary-Pass-7391"
        assert admin_client.post("/orgs/current/members", json={"email": email, "name": label, "role": role, "initial_password": temp}).status_code == 201
        c = self.signed_in(email, temp)
        assert c.post("/auth/change-password", json={"current_password": temp, "new_password": PW}).status_code == 200
        return c

    def cleanup(self) -> None:
        like = f"%{self.tag}%"
        self.x("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE email LIKE %s)", like)
        # Delete leaf tables first. Several child tables point at scenarios, controls or evidence without a cascade
        # to the organisation, so the final organisation delete would fail if any row stayed behind.
        for t in ("simulations", "scenario_control_evidence", "control_suggestions", "ai_suggestions", "risk_candidates",
                  "scenario_controls", "scenario_inputs", "scenarios", "evidence", "controls", "risk_projects", "assets", "org_context",
                  "org_skills", "reviews", "ai_changes", "org_settings", "audit_log"):
            self.x(f"DELETE FROM {t} WHERE org_id IN (SELECT id FROM organisations WHERE name LIKE %s)", like)
        self.x("DELETE FROM auth_events WHERE email LIKE %s", like)
        self.x("DELETE FROM memberships WHERE org_id IN (SELECT id FROM organisations WHERE name LIKE %s)", like)
        self.x("DELETE FROM memberships WHERE user_id IN (SELECT id FROM users WHERE email LIKE %s)", like)
        self.x("DELETE FROM users WHERE email LIKE %s", like)
        self.x("DELETE FROM organisations WHERE name LIKE %s", like)


@pytest.fixture()
def world(monkeypatch):
    if not (OWNER and APP):
        pytest.skip("no test database configured")
    monkeypatch.setenv("DATABASE_URL", APP)
    auth.reset_throttle()
    with psycopg.connect(OWNER, row_factory=dict_row) as owner:
        w = World(owner)
        try:
            yield w
        finally:
            w.cleanup()
