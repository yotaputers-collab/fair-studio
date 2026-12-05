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
    assert apply(url, MIGRATIONS) == ["001_initial", "002_auth"]
    assert {"organisations", "users", "sessions", "auth_events", "scenarios", "schema_migrations"} <= tables(url)
    assert apply(url, MIGRATIONS) == []  # nothing to do the second time


def test_database_made_before_migrations_existed_is_baselined_not_rebuilt(scratch):
    url = url_for(scratch)
    with psycopg.connect(url, autocommit=True) as c:
        c.execute((MIGRATIONS / "001_initial.sql").read_text())   # how the earlier version created it
    assert apply(url, MIGRATIONS) == ["002_auth"]
    with psycopg.connect(url) as c:
        assert [r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY 1").fetchall()] == ["001_initial", "002_auth"]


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
