import os
import subprocess
import sys
from pathlib import Path

import psycopg
from fairstudio.dbhelp import explain_db_error


def test_wrong_password_message_says_what_to_do():
    e = psycopg.OperationalError('connection failed: connection to server at "db" failed: FATAL:  password authentication failed for user "fairstudio_owner"')
    m = explain_db_error(e)
    assert "keeps the password it was first created with" in m and "docker compose down -v" in m and "ORIGINAL passwords" in m


def test_unreachable_and_other_messages():
    assert "Cannot reach the database" in explain_db_error(psycopg.OperationalError("connection failed: Connection refused"))
    assert "does not exist" in explain_db_error(psycopg.OperationalError('FATAL: database "x" does not exist'))
    assert "permission" in explain_db_error(psycopg.errors.InsufficientPrivilege("permission denied for table x")).lower()
    assert explain_db_error(RuntimeError("odd")).startswith("Database error: odd")


def test_migrate_command_fails_with_a_readable_message_not_a_traceback():
    src = str(Path(__file__).resolve().parent.parent / "src")  # test the code in this checkout, not an older installed copy
    env = {**os.environ, "DATABASE_URL": "dbname=nothing host=127.0.0.1 port=1 connect_timeout=2", "MIGRATIONS_DIR": "db/migrations",
           "PYTHONPATH": os.pathsep.join(filter(None, [src, os.environ.get("PYTHONPATH", "")]))}
    r = subprocess.run([sys.executable, "-m", "fairstudio.migrate"], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 1
    assert "Cannot reach the database" in r.stderr and "Traceback" not in r.stderr
