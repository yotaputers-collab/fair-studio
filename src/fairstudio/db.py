"""One database connection per request. The app connects as a restricted role, so row-level security always applies."""
from __future__ import annotations

import os
from typing import Iterator

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row


def connect() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise HTTPException(503, "database is not configured")
    try:
        return psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    except psycopg.OperationalError:
        raise HTTPException(503, "database is not reachable")


def db_global() -> Iterator[psycopg.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_org(conn: psycopg.Connection, org_id: str | None) -> None:
    """Scope this transaction to one organisation. With no value, tenant tables show nothing."""
    conn.execute("SELECT set_config('app.org_id', %s, true)", (org_id or "",))
