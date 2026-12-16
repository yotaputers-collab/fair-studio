"""Sign-in, sessions and role checks."""
from __future__ import annotations

import hashlib
import os
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Callable

import psycopg
from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request
from argon2.exceptions import InvalidHashError, VerificationError

from .db import db_global, set_org

COOKIE = "fs_session"
PLATFORM_COOKIE = "fs_platform_session"
ROLES = ("admin", "analyst", "reviewer", "viewer")
_ph = PasswordHasher()
_DUMMY_HASH = _ph.hash("not-a-real-password-used-for-timing")


def cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "false").lower() in ("1", "true", "yes")


def session_seconds() -> int:
    return int(float(os.environ.get("SESSION_HOURS", "12")) * 3600)


# ---- passwords ---------------------------------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    """Always does the same amount of work, whether or not the account exists (no timing hint)."""
    try:
        return _ph.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored: str) -> bool:
    return _ph.check_needs_rehash(stored)


def password_problem(password: str, email: str = "") -> str | None:
    if len(password) < 12:
        return "Use at least 12 characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    if password.strip().lower() == email.strip().lower() or len(set(password)) < 4:
        return "Choose a password that is harder to guess."
    return None


# ---- tokens ------------------------------------------------------------------------------------------------------
def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- sign-in throttling (in memory, per sign-in key; resets when the API restarts) -------------------------------
WINDOW, MAX_FAILURES = 900, 5
_failures: dict[str, deque[float]] = defaultdict(deque)


def throttled(key: str) -> bool:
    q = _failures[key]
    while q and time.monotonic() - q[0] > WINDOW:
        q.popleft()
    return len(q) >= MAX_FAILURES


def record_failure(key: str) -> None:
    _failures[key].append(time.monotonic())


def clear_failures(key: str) -> None:
    _failures.pop(key, None)


def reset_throttle() -> None:
    _failures.clear()


# ---- current request ---------------------------------------------------------------------------------------------
@dataclass
class Ctx:
    conn: psycopg.Connection
    user_id: str
    email: str
    name: str
    org_id: str | None
    org_name: str | None
    role: str | None
    must_change_password: bool
    token_hash: str


def _load(request: Request, conn: psycopg.Connection, allow_pending_password: bool) -> Ctx:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "not signed in")
    th = hash_token(token)
    r = conn.execute(
        """SELECT s.user_id, s.org_id, (s.expires_at > now()) AS live, u.email, u.name, u.is_active, u.must_change_password,
                  o.name AS org_name, m.role, m.is_active AS member_active
           FROM sessions s JOIN users u ON u.id = s.user_id
           LEFT JOIN organisations o ON o.id = s.org_id
           LEFT JOIN memberships m ON m.user_id = s.user_id AND m.org_id = s.org_id
           WHERE s.token_hash = %s""", (th,)).fetchone()
    if not r or not r["live"] or not r["is_active"] or (r["org_id"] and not r["member_active"]):
        if r and not r["live"]:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (th,))
            conn.commit()
        raise HTTPException(401, "not signed in")
    if r["must_change_password"] and not allow_pending_password:
        raise HTTPException(403, "password_change_required")
    org_id = str(r["org_id"]) if r["org_id"] else None
    set_org(conn, org_id)
    return Ctx(conn, str(r["user_id"]), r["email"], r["name"] or "", org_id, r["org_name"], r["role"],
               r["must_change_password"], th)


def get_ctx(request: Request, conn: psycopg.Connection = Depends(db_global)) -> Ctx:
    return _load(request, conn, allow_pending_password=False)


def get_ctx_any(request: Request, conn: psycopg.Connection = Depends(db_global)) -> Ctx:
    """Also accepts a user who must still change their password (for /auth/me, change-password, logout)."""
    return _load(request, conn, allow_pending_password=True)


def role_required(*roles: str) -> Callable[..., Ctx]:
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if ctx.role not in roles:
            raise HTTPException(403, "Your role does not allow this")
        return ctx
    return dep


require_admin = role_required("admin")
require_analyst = role_required("admin", "analyst")
require_reviewer = role_required("admin", "reviewer")


# ---- platform owner (manages organisations outside every organisation) ---------------------------------------------
@dataclass
class PlatformCtx:
    conn: psycopg.Connection
    user_id: str
    email: str
    name: str
    token_hash: str


def get_platform_owner(request: Request, conn: psycopg.Connection = Depends(db_global)) -> PlatformCtx:
    token = request.cookies.get(PLATFORM_COOKIE)
    if not token:
        raise HTTPException(401, "not signed in")
    th = hash_token(token)
    r = conn.execute(
        """SELECT s.user_id, (s.expires_at > now()) AS live, u.email, u.name, u.is_active, u.is_platform_owner
           FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = %s""", (th,)).fetchone()
    if not r or not r["live"] or not r["is_active"] or not r["is_platform_owner"]:
        if r and not r["live"]:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (th,))
            conn.commit()
        raise HTTPException(401, "not signed in")
    # Platform work is outside every organisation: tenant tables stay closed.
    set_org(conn, None)
    return PlatformCtx(conn, str(r["user_id"]), r["email"], r["name"] or "", th)
