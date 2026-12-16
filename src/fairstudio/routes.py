"""Sign-in and organisation/member management endpoints."""
from __future__ import annotations

import re
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import auth
from .auth import Ctx, ROLES, get_ctx_any, require_admin
from .db import db_global, set_org

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Role = Literal["admin", "analyst", "reviewer", "viewer"]
auth_router = APIRouter(prefix="/auth", tags=["auth"])
orgs_router = APIRouter(prefix="/orgs", tags=["organisations"])


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")) or "unknown"


def _email(value: str) -> str:
    v = value.strip().lower()
    if len(v) > 254 or not EMAIL.match(v):
        raise HTTPException(422, "Enter a valid email address")
    return v


def _event(conn: psycopg.Connection, type_: str, user_id=None, email=None, ip=None) -> None:
    conn.execute("INSERT INTO auth_events (user_id, email, type, ip) VALUES (%s, %s, %s, %s)", (user_id, email, type_, ip))


def _orgs(conn: psycopg.Connection, user_id: str) -> list[dict]:
    rows = conn.execute("""SELECT o.id, o.name, m.role FROM memberships m JOIN organisations o ON o.id = m.org_id
                           WHERE m.user_id = %s AND m.is_active ORDER BY m.created_at, o.name""", (user_id,)).fetchall()
    return [{"id": str(r["id"]), "name": r["name"], "role": r["role"]} for r in rows]


def _me(conn: psycopg.Connection, ctx_user: dict, org_id: str | None) -> dict:
    orgs = _orgs(conn, ctx_user["id"])
    cur = next((o for o in orgs if o["id"] == org_id), None)
    return {"user": {"id": ctx_user["id"], "email": ctx_user["email"], "name": ctx_user["name"]},
            "org": cur, "orgs": orgs, "must_change_password": ctx_user["must_change_password"]}


def _audit(ctx: Ctx, type_: str, detail: dict) -> None:
    ctx.conn.execute("INSERT INTO audit_log (org_id, user_id, type, detail) VALUES (%s, %s, %s, %s)",
                     (ctx.org_id, ctx.user_id, type_, Jsonb(detail)))


# ---- sign in / out -------------------------------------------------------------------------------------------------
class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


@auth_router.post("/login")
def login(body: LoginIn, request: Request, response: Response, conn: psycopg.Connection = Depends(db_global)) -> dict:
    email, ip = body.email.strip().lower(), _client_ip(request)
    key = f"{ip}|{email}"
    if auth.throttled(key):
        raise HTTPException(429, "Too many sign-in attempts. Wait a few minutes and try again.")
    u = conn.execute("SELECT id, email, name, password_hash, is_active, must_change_password FROM users WHERE email = %s", (email,)).fetchone()
    ok = auth.verify_password(u["password_hash"] if u else None, body.password) and bool(u and u["is_active"])
    if not ok:
        auth.record_failure(key)
        _event(conn, "login_failed", u["id"] if u else None, email, ip)
        conn.commit()  # keep the record even though we are about to raise
        raise HTTPException(401, "Email or password is incorrect")
    orgs = _orgs(conn, str(u["id"]))
    if not orgs:
        raise HTTPException(403, "Your account is not a member of any active organisation. Ask an administrator.")
    if auth.needs_rehash(u["password_hash"]):
        conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (auth.hash_password(body.password), u["id"]))
    token = auth.new_token()
    conn.execute("INSERT INTO sessions (token_hash, user_id, org_id, expires_at) VALUES (%s, %s, %s, now() + make_interval(secs => %s))",
                 (auth.hash_token(token), u["id"], orgs[0]["id"], auth.session_seconds()))
    _event(conn, "login", u["id"], email, ip)
    auth.clear_failures(key)
    response.set_cookie(auth.COOKIE, token, max_age=auth.session_seconds(), httponly=True, samesite="lax",
                        secure=auth.cookie_secure(), path="/")
    return _me(conn, {"id": str(u["id"]), "email": u["email"], "name": u["name"] or "",
                      "must_change_password": u["must_change_password"]}, orgs[0]["id"])


@auth_router.get("/me")
def me(ctx: Ctx = Depends(get_ctx_any)) -> dict:
    return _me(ctx.conn, {"id": ctx.user_id, "email": ctx.email, "name": ctx.name,
                          "must_change_password": ctx.must_change_password}, ctx.org_id)


@auth_router.post("/logout")
def logout(response: Response, ctx: Ctx = Depends(get_ctx_any)) -> dict:
    ctx.conn.execute("DELETE FROM sessions WHERE token_hash = %s", (ctx.token_hash,))
    _event(ctx.conn, "logout", ctx.user_id, ctx.email)
    response.delete_cookie(auth.COOKIE, path="/")
    return {"status": "signed out"}


class SwitchIn(BaseModel):
    org_id: str = Field(max_length=64)


@auth_router.post("/switch-org")
def switch_org(body: SwitchIn, ctx: Ctx = Depends(get_ctx_any)) -> dict:
    if ctx.must_change_password:
        raise HTTPException(403, "password_change_required")
    try:
        ok = ctx.conn.execute("SELECT 1 FROM memberships WHERE user_id = %s AND org_id = %s AND is_active",
                              (ctx.user_id, body.org_id)).fetchone()
    except psycopg.errors.InvalidTextRepresentation:
        ctx.conn.rollback()
        ok = None
    if not ok:
        raise HTTPException(403, "You are not a member of that organisation")
    ctx.conn.execute("UPDATE sessions SET org_id = %s WHERE token_hash = %s", (body.org_id, ctx.token_hash))
    return _me(ctx.conn, {"id": ctx.user_id, "email": ctx.email, "name": ctx.name, "must_change_password": False}, body.org_id)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@auth_router.post("/change-password")
def change_password(body: ChangePasswordIn, ctx: Ctx = Depends(get_ctx_any)) -> dict:
    row = ctx.conn.execute("SELECT password_hash FROM users WHERE id = %s", (ctx.user_id,)).fetchone()
    if not auth.verify_password(row["password_hash"], body.current_password):
        raise HTTPException(400, "Your current password is not correct")
    problem = auth.password_problem(body.new_password, ctx.email)
    if problem:
        raise HTTPException(422, problem)
    if body.new_password == body.current_password:
        raise HTTPException(422, "Choose a password different from the current one")
    ctx.conn.execute("UPDATE users SET password_hash = %s, must_change_password = false WHERE id = %s",
                     (auth.hash_password(body.new_password), ctx.user_id))
    ctx.conn.execute("DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s", (ctx.user_id, ctx.token_hash))
    _event(ctx.conn, "password_changed", ctx.user_id, ctx.email)
    return {"status": "password changed"}


# ---- members of the current organisation (admins only) ------------------------------------------------------------
class MemberIn(BaseModel):
    email: str = Field(max_length=254)
    name: str = Field(default="", max_length=200)
    role: Role
    initial_password: str | None = Field(default=None, max_length=256)


class MemberPatch(BaseModel):
    role: Role | None = None
    is_active: bool | None = None


class ResetIn(BaseModel):
    initial_password: str = Field(max_length=256)


class OrgIn(BaseModel):
    name: str = Field(default="", max_length=200)
    admin_email: str = Field(max_length=254)
    admin_name: str = Field(default="", max_length=200)
    initial_password: str | None = Field(default=None, max_length=256)


@orgs_router.post("", status_code=201)
def create_org(body: OrgIn, ctx: Ctx = Depends(require_admin)) -> dict:
    """Create an organisation and its first admin. Only an admin of the current organisation can do this."""
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Give the organisation a name")
    # Lock on the name, so two simultaneous requests cannot both pass the duplicate check.
    ctx.conn.execute("SELECT pg_advisory_xact_lock(hashtext(lower(%s)))", (name,))
    if ctx.conn.execute("SELECT 1 FROM organisations WHERE lower(name) = lower(%s)", (name,)).fetchone():
        raise HTTPException(409, "An organisation with this name already exists")
    email = _email(body.admin_email)
    user = ctx.conn.execute("SELECT id, is_active FROM users WHERE email = %s", (email,)).fetchone()
    if user:
        if not user["is_active"]:
            raise HTTPException(409, "That account is switched off. Ask an administrator to switch it on.")
        user_id = str(user["id"])
    else:
        if not body.initial_password:
            raise HTTPException(422, "Set a temporary password for the new admin")
        problem = auth.password_problem(body.initial_password, email)
        if problem:
            raise HTTPException(422, problem)
        user_id = str(ctx.conn.execute(
            "INSERT INTO users (email, name, password_hash, must_change_password) VALUES (%s, %s, %s, true) RETURNING id",
            (email, body.admin_name.strip(), auth.hash_password(body.initial_password))).fetchone()["id"])
    org_id = str(ctx.conn.execute("INSERT INTO organisations (name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"])
    ctx.conn.execute("INSERT INTO memberships (org_id, user_id, role) VALUES (%s, %s, 'admin')", (org_id, user_id))
    # The audit row belongs to the new organisation, so scope the insert to it.
    set_org(ctx.conn, org_id)
    ctx.conn.execute("INSERT INTO audit_log (org_id, user_id, type, detail) VALUES (%s, %s, 'org_admin_created', %s)",
                     (org_id, ctx.user_id, Jsonb({"via": "web", "email": email})))
    set_org(ctx.conn, ctx.org_id)
    return {"org_id": org_id, "name": name, "new_user": user is None, "admin": _member(ctx.conn, org_id, user_id)}


def _member(conn: psycopg.Connection, org_id: str, user_id: str) -> dict | None:
    r = conn.execute("""SELECT u.id, u.email, u.name, m.role, m.is_active, m.created_at, u.must_change_password
                        FROM memberships m JOIN users u ON u.id = m.user_id WHERE m.org_id = %s AND m.user_id = %s""",
                     (org_id, user_id)).fetchone()
    if not r:
        return None
    return {"user_id": str(r["id"]), "email": r["email"], "name": r["name"] or "", "role": r["role"],
            "is_active": r["is_active"], "must_change_password": r["must_change_password"], "created_at": r["created_at"].isoformat()}


@orgs_router.get("/current/members")
def list_members(ctx: Ctx = Depends(require_admin)) -> list[dict]:
    rows = ctx.conn.execute("""SELECT u.id FROM memberships m JOIN users u ON u.id = m.user_id
                               WHERE m.org_id = %s ORDER BY m.created_at, u.email""", (ctx.org_id,)).fetchall()
    return [_member(ctx.conn, ctx.org_id, str(r["id"])) for r in rows]


@orgs_router.post("/current/members", status_code=201)
def add_member(body: MemberIn, ctx: Ctx = Depends(require_admin)) -> dict:
    email = _email(body.email)
    user = ctx.conn.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone()
    if user:
        if ctx.conn.execute("SELECT 1 FROM memberships WHERE org_id = %s AND user_id = %s", (ctx.org_id, user["id"])).fetchone():
            raise HTTPException(409, "That person is already a member of this organisation")
        user_id = str(user["id"])
    else:
        if not body.initial_password:
            raise HTTPException(422, "Set an initial password for the new user")
        problem = auth.password_problem(body.initial_password, email)
        if problem:
            raise HTTPException(422, problem)
        user_id = str(ctx.conn.execute(
            "INSERT INTO users (email, name, password_hash, must_change_password) VALUES (%s, %s, %s, true) RETURNING id",
            (email, body.name.strip(), auth.hash_password(body.initial_password))).fetchone()["id"])
    ctx.conn.execute("INSERT INTO memberships (org_id, user_id, role) VALUES (%s, %s, %s)", (ctx.org_id, user_id, body.role))
    _audit(ctx, "member_added", {"user_id": user_id, "email": email, "role": body.role, "new_user": user is None})
    return _member(ctx.conn, ctx.org_id, user_id)  # type: ignore[return-value]


def _other_admins(ctx: Ctx, user_id: str) -> int:
    return ctx.conn.execute("SELECT count(*) AS n FROM memberships WHERE org_id = %s AND role = 'admin' AND is_active AND user_id <> %s",
                            (ctx.org_id, user_id)).fetchone()["n"]


@orgs_router.patch("/current/members/{user_id}")
def update_member(user_id: str, body: MemberPatch, ctx: Ctx = Depends(require_admin)) -> dict:
    try:
        cur = _member(ctx.conn, ctx.org_id, user_id)  # type: ignore[arg-type]
    except psycopg.errors.InvalidTextRepresentation:
        ctx.conn.rollback(); cur = None
    if not cur:
        raise HTTPException(404, "No such member")
    role = body.role or cur["role"]
    active = cur["is_active"] if body.is_active is None else body.is_active
    if cur["role"] == "admin" and cur["is_active"] and not (role == "admin" and active) and _other_admins(ctx, user_id) == 0:
        raise HTTPException(409, "An organisation needs at least one active admin")
    ctx.conn.execute("UPDATE memberships SET role = %s, is_active = %s WHERE org_id = %s AND user_id = %s", (role, active, ctx.org_id, user_id))
    _audit(ctx, "member_updated", {"user_id": user_id, "role": role, "is_active": active})
    return _member(ctx.conn, ctx.org_id, user_id)  # type: ignore[return-value]


@orgs_router.post("/current/members/{user_id}/reset-password")
def reset_password(user_id: str, body: ResetIn, ctx: Ctx = Depends(require_admin)) -> dict:
    try:
        cur = _member(ctx.conn, ctx.org_id, user_id)  # type: ignore[arg-type]
    except psycopg.errors.InvalidTextRepresentation:
        ctx.conn.rollback(); cur = None
    if not cur:
        raise HTTPException(404, "No such member")
    problem = auth.password_problem(body.initial_password, cur["email"])
    if problem:
        raise HTTPException(422, problem)
    ctx.conn.execute("UPDATE users SET password_hash = %s, must_change_password = true WHERE id = %s", (auth.hash_password(body.initial_password), user_id))
    ctx.conn.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
    _audit(ctx, "password_reset", {"user_id": user_id})
    return {"status": "password reset; the user must choose a new one at next sign-in"}
