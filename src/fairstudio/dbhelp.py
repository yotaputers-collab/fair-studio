"""Plain-language explanations for the database errors people actually hit when starting the stack."""
from __future__ import annotations


def explain_db_error(e: BaseException) -> str:
    msg = str(e)
    low = msg.lower()
    first = msg.strip().splitlines()[0] if msg.strip() else type(e).__name__
    if "password authentication failed" in low:
        return ("The database refused the password.\n"
                "A database keeps the password it was first created with: changing DB_OWNER_PASSWORD or APP_DB_PASSWORD in .env later does not change it.\n"
                "Fix: either put the ORIGINAL passwords back in .env, or, if nothing in the database is worth keeping, delete it and start fresh with\n"
                "    docker compose down -v\n    docker compose up --build\n"
                f"(detail: {first})")
    if any(s in low for s in ("connection refused", "could not translate host", "name or service not known", "timeout expired", "no route to host")):
        return ("Cannot reach the database. Check that the database container is running and healthy (docker compose ps), "
                "and that PGHOST and the port are right.\n" f"(detail: {first})")
    if "does not exist" in low and "database" in low:
        return f"The database named in the settings does not exist.\n(detail: {first})"
    if "permission denied" in low:
        return ("The database user does not have permission for this.\n"
                "If the database was created by an older version, run the migrate service as the owner: docker compose run --rm migrate\n"
                f"(detail: {first})")
    return f"Database error: {first}"
