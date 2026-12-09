"""Command-line administration. Create the first organisation and its first admin:

    docker compose run --rm api python -m fairstudio.admin create-org-admin --org "My Bank" --email you@example.com --name "Your Name"
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

import psycopg
from psycopg.rows import dict_row

from .auth import hash_password, password_problem
from .dbhelp import explain_db_error
from .db import set_org


def create_org_admin(conn: psycopg.Connection, org_name: str, email: str, name: str, password: str | None) -> dict:
    email = email.strip().lower()
    org = conn.execute("SELECT id FROM organisations WHERE name = %s", (org_name,)).fetchone()
    org_id = org["id"] if org else conn.execute("INSERT INTO organisations (name) VALUES (%s) RETURNING id", (org_name,)).fetchone()["id"]
    user = conn.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone()
    if user is None:
        if not password:
            raise ValueError("a password is required for a new user")
        problem = password_problem(password, email)
        if problem:
            raise ValueError(problem)
        user_id = conn.execute("INSERT INTO users (email, name, password_hash) VALUES (%s, %s, %s) RETURNING id",
                               (email, name, hash_password(password))).fetchone()["id"]
    else:
        user_id = user["id"]
    conn.execute("""INSERT INTO memberships (org_id, user_id, role) VALUES (%s, %s, 'admin')
                    ON CONFLICT (org_id, user_id) DO UPDATE SET role = 'admin', is_active = true""", (org_id, user_id))
    set_org(conn, str(org_id))
    conn.execute("INSERT INTO audit_log (org_id, user_id, type, detail) VALUES (%s, %s, 'org_admin_created', %s)",
                 (org_id, user_id, psycopg.types.json.Jsonb({"via": "cli", "email": email})))
    return {"org_id": str(org_id), "user_id": str(user_id), "email": email}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="fairstudio.admin")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-org-admin", help="create an organisation (if needed) and an admin user")
    c.add_argument("--org", required=True); c.add_argument("--email", required=True); c.add_argument("--name", default="")
    c.add_argument("--password-env", help="read the password from this environment variable instead of asking")
    a = p.parse_args(argv)
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set")
    password = os.environ.get(a.password_env) if a.password_env else None
    try:
        conn_cm = psycopg.connect(url, row_factory=dict_row)
    except psycopg.Error as e:
        sys.exit(f"Could not connect to the database.\n{explain_db_error(e)}")
    with conn_cm as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE email = %s", (a.email.strip().lower(),)).fetchone()
        if not exists and not password:
            password = getpass.getpass("Password (at least 12 characters): ")
            if password != getpass.getpass("Repeat password: "):
                sys.exit("Passwords do not match")
        try:
            out = create_org_admin(conn, a.org, a.email, a.name, password)
        except ValueError as e:
            sys.exit(str(e))
        conn.commit()
    print(f"Done. {out['email']} is an admin of '{a.org}'.")


if __name__ == "__main__":
    main()
