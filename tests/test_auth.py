import json
import pytest
from conftest import PW, make_client, needs_db
from fairstudio import auth
from fairstudio.admin import create_org_admin, create_platform_owner

pytestmark = needs_db
SCN = json.load(open("examples/scn_01.json"))
SIM = {"scenario": SCN, "n": 500, "seed": 1}


def test_login_sets_a_locked_down_cookie_and_returns_who_you_are(world):
    c = make_client()
    r = c.post("/auth/login", json={"email": world.admin.upper(), "password": PW})  # email is case-insensitive
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "fs_session=" in cookie
    body = r.json()
    assert body["org"]["role"] == "admin" and body["org"]["name"] == world.org_a and not body["must_change_password"]
    assert "hash" not in r.text and PW not in r.text
    assert c.get("/auth/me").json()["user"]["email"] == world.admin
    # only a hash of the token is stored
    token = c.cookies["fs_session"]
    assert world.q("SELECT 1 FROM sessions WHERE token_hash = %s", token) == []
    assert world.q("SELECT 1 FROM sessions WHERE token_hash = %s", auth.hash_token(token))


def test_wrong_password_and_unknown_user_look_the_same_and_are_recorded(world):
    c = make_client()
    a = c.post("/auth/login", json={"email": world.admin, "password": "wrong-password-123"})
    b = c.post("/auth/login", json={"email": "nobody@example.test", "password": "wrong-password-123"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    assert world.q("SELECT 1 FROM auth_events WHERE email = %s AND type = 'login_failed'", world.admin)
    assert "fs_session" not in c.cookies


def test_too_many_failures_lock_further_attempts_even_with_the_right_password(world):
    c = make_client()
    for _ in range(5):
        assert c.post("/auth/login", json={"email": world.admin, "password": "wrong-password-123"}).status_code == 401
    assert c.post("/auth/login", json={"email": world.admin, "password": PW}).status_code == 429


def test_state_changing_requests_need_the_csrf_header(world):
    c = make_client(header=False)
    assert c.post("/auth/login", json={"email": world.admin, "password": PW}).status_code == 403
    assert c.get("/health").status_code == 200


def test_everything_protected_needs_a_session(world):
    c = make_client()
    assert c.post("/simulate", json=SIM).status_code == 401
    assert c.get("/skills").status_code == 401
    assert c.get("/orgs/current/members").status_code == 401
    assert c.get("/auth/me").status_code == 401


def test_roles_decide_what_you_can_do(world):
    admin = world.signed_in()
    people = {r: world.member(admin, r, r) for r in ("analyst", "reviewer", "viewer")}
    assert admin.post("/simulate", json=SIM).status_code == 200
    assert people["analyst"].post("/simulate", json=SIM).status_code == 200
    assert people["reviewer"].post("/simulate", json=SIM).status_code == 403
    assert people["viewer"].post("/simulate", json=SIM).status_code == 403
    for c in people.values():
        assert c.get("/skills").status_code == 200
        assert c.get("/orgs/current/members").status_code == 403
    assert len(admin.get("/orgs/current/members").json()) == 4


def test_new_users_must_change_their_temporary_password_first(world):
    admin = world.signed_in()
    email, temp = world.email("newbie"), "Temporary-Pass-7391"
    admin.post("/orgs/current/members", json={"email": email, "name": "N", "role": "analyst", "initial_password": temp})
    c1, c2 = world.signed_in(email, temp), world.signed_in(email, temp)
    me = c1.get("/auth/me").json()
    assert me["must_change_password"] is True
    assert c1.get("/skills").status_code == 403 and c1.get("/skills").json()["detail"] == "password_change_required"
    assert c1.post("/simulate", json=SIM).status_code == 403
    assert c1.post("/auth/change-password", json={"current_password": "nope-nope-nope", "new_password": PW}).status_code == 400
    assert c1.post("/auth/change-password", json={"current_password": temp, "new_password": "short"}).status_code == 422
    assert c1.post("/auth/change-password", json={"current_password": temp, "new_password": temp}).status_code == 422
    assert c1.post("/auth/change-password", json={"current_password": temp, "new_password": PW}).status_code == 200
    assert c1.get("/skills").status_code == 200
    assert c2.get("/auth/me").status_code == 401  # other sessions were signed out
    assert make_client().post("/auth/login", json={"email": email, "password": temp}).status_code == 401


def test_organisations_are_separate_and_switching_is_checked(world):
    world.org_b_admin(world.admin)                      # same person, also in B
    world.x("UPDATE memberships SET role = 'viewer' WHERE org_id = (SELECT id FROM organisations WHERE name = %s)", world.org_b)
    other = world.email("only-b")
    world.org_b_admin(other)
    c = world.signed_in()
    me = c.get("/auth/me").json()
    assert [o["name"] for o in me["orgs"]] == [world.org_a, world.org_b] and me["org"]["name"] == world.org_a
    emails = {m["email"] for m in c.get("/orgs/current/members").json()}
    assert world.admin in emails and other not in emails           # B's people are invisible from A
    b_id = next(o["id"] for o in me["orgs"] if o["name"] == world.org_b)
    switched = c.post("/auth/switch-org", json={"org_id": b_id}).json()
    assert switched["org"]["role"] == "viewer"
    assert c.get("/orgs/current/members").status_code == 403 and c.post("/simulate", json=SIM).status_code == 403
    outsider = world.q("INSERT INTO organisations (name) VALUES (%s) RETURNING id", f"Org C {world.tag}")[0]["id"]
    assert c.post("/auth/switch-org", json={"org_id": str(outsider)}).status_code == 403
    assert c.post("/auth/switch-org", json={"org_id": "not-a-uuid"}).status_code == 403
    assert c.get("/auth/me").json()["org"]["name"] == world.org_b   # unchanged by the failed attempts


def test_an_organisation_always_keeps_an_admin(world):
    admin = world.signed_in()
    me_id = admin.get("/auth/me").json()["user"]["id"]
    assert admin.patch(f"/orgs/current/members/{me_id}", json={"role": "viewer"}).status_code == 409
    assert admin.patch(f"/orgs/current/members/{me_id}", json={"is_active": False}).status_code == 409
    second = world.member(admin, "second", "analyst")
    sid = second.get("/auth/me").json()["user"]["id"]
    assert admin.patch(f"/orgs/current/members/{sid}", json={"role": "admin"}).json()["role"] == "admin"
    assert admin.patch(f"/orgs/current/members/{me_id}", json={"role": "viewer"}).status_code == 200  # now allowed
    assert admin.post("/simulate", json=SIM).status_code == 403                                    # takes effect at once


def test_deactivating_someone_signs_them_out_immediately(world):
    admin = world.signed_in()
    analyst = world.member(admin, "temp", "analyst")
    uid = analyst.get("/auth/me").json()["user"]["id"]
    assert analyst.post("/simulate", json=SIM).status_code == 200
    assert admin.patch(f"/orgs/current/members/{uid}", json={"is_active": False}).status_code == 200
    assert analyst.post("/simulate", json=SIM).status_code == 401
    assert make_client().post("/auth/login", json={"email": world.email("temp"), "password": PW}).status_code == 403  # no active org


def test_adding_and_editing_members_is_validated(world):
    admin = world.signed_in()
    base = {"name": "X", "role": "viewer", "initial_password": "Temporary-Pass-7391"}
    assert admin.post("/orgs/current/members", json={**base, "email": "not-an-email"}).status_code == 422
    assert admin.post("/orgs/current/members", json={**base, "email": world.email("a"), "initial_password": "short"}).status_code == 422
    assert admin.post("/orgs/current/members", json={"email": world.email("a"), "role": "viewer"}).status_code == 422
    assert admin.post("/orgs/current/members", json={**base, "email": world.email("a"), "role": "boss"}).status_code == 422
    assert admin.post("/orgs/current/members", json={**base, "email": world.email("a")}).status_code == 201
    assert admin.post("/orgs/current/members", json={**base, "email": world.email("a")}).status_code == 409
    assert admin.patch("/orgs/current/members/00000000-0000-0000-0000-000000000000", json={"role": "viewer"}).status_code == 404
    assert admin.patch("/orgs/current/members/not-a-uuid", json={"role": "viewer"}).status_code == 404
    assert admin.get("/auth/me").status_code == 200  # the failed requests did not break the session


def test_admin_can_reset_a_password(world):
    admin = world.signed_in()
    analyst = world.member(admin, "forgetful", "analyst")
    uid = analyst.get("/auth/me").json()["user"]["id"]
    assert admin.post(f"/orgs/current/members/{uid}/reset-password", json={"initial_password": "short"}).status_code == 422
    assert admin.post(f"/orgs/current/members/{uid}/reset-password", json={"initial_password": "Another-Temp-5523"}).status_code == 200
    assert analyst.get("/auth/me").status_code == 401
    c = world.signed_in(world.email("forgetful"), "Another-Temp-5523")
    assert c.get("/auth/me").json()["must_change_password"] is True


def test_logout_and_expiry_end_the_session(world):
    c = world.signed_in(); token = c.cookies["fs_session"]
    assert c.post("/auth/logout").status_code == 200
    stolen = make_client(); stolen.cookies.set("fs_session", token)
    assert stolen.get("/auth/me").status_code == 401
    c2 = world.signed_in()
    world.x("UPDATE sessions SET expires_at = now() - interval '1 minute' WHERE user_id = (SELECT id FROM users WHERE email = %s)", world.admin)
    assert c2.get("/auth/me").status_code == 401
    assert world.q("SELECT 1 FROM sessions WHERE user_id = (SELECT id FROM users WHERE email = %s)", world.admin) == []


def test_changes_are_written_to_the_audit_trail(world):
    admin = world.signed_in()
    world.member(admin, "audited", "viewer")
    rows = world.q("SELECT type FROM audit_log WHERE org_id = (SELECT id FROM organisations WHERE name = %s)", world.org_a)
    assert "member_added" in {r["type"] for r in rows} and "org_admin_created" in {r["type"] for r in rows}
    assert world.q("SELECT 1 FROM auth_events WHERE email = %s AND type = 'login'", world.admin)


def test_admin_command_creates_orgs_and_reuses_existing_people(world):
    out = create_org_admin(world.owner, f"Org D {world.tag}", world.admin, "ignored", None); world.owner.commit()  # existing user: no password needed
    assert out["email"] == world.admin
    me = world.signed_in().get("/auth/me").json()
    assert {o["name"] for o in me["orgs"]} == {world.org_a, f"Org D {world.tag}"}
    with pytest.raises(ValueError):
        create_org_admin(world.owner, f"Org E {world.tag}", world.email("brand-new"), "x", None)
    with pytest.raises(ValueError):
        create_org_admin(world.owner, f"Org E {world.tag}", world.email("brand-new"), "x", "short")
    world.owner.rollback()


def test_platform_owner_creates_an_organisation_and_its_first_admin(world):
    admin = world.signed_in()
    org_new, new_email, temp = f"Org Web {world.tag}", world.email("webadmin"), "Temporary-Pass-7391"
    base = {"name": org_new, "admin_email": new_email, "admin_name": "Web Admin", "initial_password": temp}
    analyst = world.member(admin, "plain", "analyst")
    # an organisation admin can no longer create organisations or use the platform page
    assert analyst.post("/orgs", json=base).status_code in (404, 405)
    assert admin.post("/orgs", json=base).status_code in (404, 405)
    assert admin.get("/platform/orgs").status_code == 401
    assert make_client().post("/platform/auth/login", json={"email": world.admin, "password": PW}).status_code == 401
    assert make_client().post("/platform/auth/login", json={"email": world.platform_email, "password": "wrong-password-123"}).status_code == 401
    p = world.platform_client()
    token = p.cookies["fs_platform_session"]
    assert "fs_session" not in p.cookies
    assert world.q("SELECT 1 FROM sessions WHERE token_hash = %s AND org_id IS NULL", auth.hash_token(token))
    assert p.get("/platform/auth/me").json()["user"]["email"] == world.platform_email
    blank = p.post("/platform/orgs", json={**base, "name": "   "})
    assert blank.status_code == 422 and blank.json()["detail"] == "Give the organisation a name"
    assert p.post("/platform/orgs", json={**base, "name": world.org_a}).status_code == 409
    dup = p.post("/platform/orgs", json={**base, "name": world.org_a.upper()})
    assert dup.status_code == 409 and dup.json()["detail"] == "An organisation with this name already exists"
    assert p.post("/platform/orgs", json={**base, "admin_email": "not-an-email"}).status_code == 422
    assert p.post("/platform/orgs", json={**base, "initial_password": None}).status_code == 422
    assert p.post("/platform/orgs", json={**base, "initial_password": "short"}).status_code == 422
    r = p.post("/platform/orgs", json=base)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["name"] == org_new and out["new_user"] is True and out["admin"]["role"] == "admin"
    c = world.signed_in(new_email, temp)
    me = c.get("/auth/me").json()
    assert me["org"]["name"] == org_new and me["must_change_password"] is True
    assert c.post("/auth/change-password", json={"current_password": temp, "new_password": PW}).status_code == 200
    assert c.get("/auth/me").json()["org"]["role"] == "admin"
    assert world.q("SELECT 1 FROM audit_log WHERE org_id = %s AND type = 'org_admin_created'", out["org_id"])
    listed = p.get("/platform/orgs").json()
    mine = next(o for o in listed if o["id"] == out["org_id"])
    assert mine["people"] == 1 and mine["projects"] == 0
    # an existing person can be the first admin and keeps their own password
    existing = world.email("already")
    assert admin.post("/orgs/current/members", json={"email": existing, "name": "Already", "role": "analyst", "initial_password": temp}).status_code == 201
    ex = world.signed_in(existing, temp)
    assert ex.post("/auth/change-password", json={"current_password": temp, "new_password": PW}).status_code == 200
    org_two = f"Org Web Two {world.tag}"
    r2 = p.post("/platform/orgs", json={"name": org_two, "admin_email": existing, "admin_name": "ignored"})
    assert r2.status_code == 201 and r2.json()["new_user"] is False
    assert org_two in {o["name"] for o in ex.get("/auth/me").json()["orgs"]}
    # an account that is switched off cannot be the first admin
    world.x("UPDATE users SET is_active = false WHERE email = %s", existing)
    off = p.post("/platform/orgs", json={"name": f"Org Off {world.tag}", "admin_email": existing})
    assert off.status_code == 409 and off.json()["detail"] == "That account is switched off. Ask an administrator to switch it on."


def test_platform_owner_deletes_an_organisation_and_all_its_data(world):
    p = world.platform_client()
    org_new, new_email, temp = f"Org Del {world.tag}", world.email("deladmin"), "Temporary-Pass-7391"
    r = p.post("/platform/orgs", json={"name": org_new, "admin_email": new_email, "admin_name": "Del Admin", "initial_password": temp})
    assert r.status_code == 201, r.text
    oid = r.json()["org_id"]
    c = world.signed_in(new_email, temp)
    assert c.post("/auth/change-password", json={"current_password": temp, "new_password": PW}).status_code == 200
    pr = c.post("/risk-projects", json={"name": "P1", "year": 2026, "risk_score": 0, "note": ""})
    assert pr.status_code == 201, pr.text
    world.x("INSERT INTO scenarios (org_id, project_id, code, name) VALUES (%s, %s, 'SCN-DEL', 'Delete me')", oid, pr.json()["id"])
    world.x("INSERT INTO controls (org_id, project_id, code, name) VALUES (%s, %s, 'CTRL-DEL', 'Delete me')", oid, pr.json()["id"])
    # only the platform owner can delete, and the name must match
    assert world.signed_in().request("DELETE", f"/platform/orgs/{oid}", json={"confirm_name": org_new}).status_code == 401
    wrong = p.request("DELETE", f"/platform/orgs/{oid}", json={"confirm_name": "Wrong name"})
    assert wrong.status_code == 422 and wrong.json()["detail"] == "Type the organisation name exactly to confirm"
    assert p.request("DELETE", "/platform/orgs/00000000-0000-0000-0000-000000000000", json={"confirm_name": "x"}).status_code == 404
    assert p.request("DELETE", "/platform/orgs/not-a-uuid", json={"confirm_name": "x"}).status_code == 404
    assert world.q("SELECT 1 FROM organisations WHERE id = %s", oid)                    # the failed attempts changed nothing
    d = p.request("DELETE", f"/platform/orgs/{oid}", json={"confirm_name": org_new})
    assert d.status_code == 200, d.text
    assert world.q("SELECT 1 FROM organisations WHERE id = %s", oid) == []
    assert world.q("SELECT 1 FROM risk_projects WHERE org_id = %s", oid) == []
    assert world.q("SELECT 1 FROM scenarios WHERE code = 'SCN-DEL'") == []
    assert world.q("SELECT 1 FROM controls WHERE code = 'CTRL-DEL'") == []
    assert world.q("SELECT 1 FROM memberships WHERE org_id = %s", oid) == []
    assert world.q("SELECT 1 FROM users WHERE email = %s", new_email) == []           # the account went with the organisation
    assert world.q("SELECT 1 FROM organisations WHERE name = %s", world.org_a)          # other organisations stay
    assert world.q("SELECT 1 FROM auth_events WHERE type = 'org_deleted' AND email = %s", world.platform_email)
    assert p.get("/platform/auth/me").status_code == 200


def test_platform_owner_command_and_logout(world):
    # an existing account keeps its password and can be made a platform owner
    out = create_platform_owner(world.owner, world.admin, "ignored", None); world.owner.commit()
    assert out["email"] == world.admin
    p = world.platform_client(world.admin)
    assert p.post("/platform/auth/logout").status_code == 200
    assert p.get("/platform/auth/me").status_code == 401
    with pytest.raises(ValueError):
        create_platform_owner(world.owner, world.email("new-platform"), "x", None)
    with pytest.raises(ValueError):
        create_platform_owner(world.owner, world.email("new-platform"), "x", "short")
    world.owner.rollback()


def test_password_rules():
    assert auth.password_problem("short") and auth.password_problem("a" * 200)
    assert auth.password_problem("aaaaaaaaaaaaaaaa") and auth.password_problem("me@example.com@@@@", "ME@example.com@@@@")
    assert auth.password_problem(PW) is None
    assert auth.verify_password(None, "anything") is False
    h = auth.hash_password(PW)
    assert auth.verify_password(h, PW) and not auth.verify_password(h, PW + "x")
