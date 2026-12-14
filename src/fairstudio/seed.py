"""Fill a demo organisation with data, so every screen has something to show.

    docker compose run --rm api python -m fairstudio.seed \
        --org "Demo Bank" --email demo@fairstudio.local --name "Demo Admin" --password-env DEMO_PASSWORD

The command is safe to repeat: it skips any control, asset or scenario whose code or name already exists.
It makes 4 scenarios, 20 controls, 5 assets, 5 evidence records and an appetite of 50,000,000.
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import os
import sys

import psycopg
from psycopg.rows import dict_row

from . import store
from .admin import create_org_admin
from .auth import Ctx
from .db import set_org
from .dbhelp import explain_db_error

DEMO = "Demo Bank"
APPETITE = 50_000_000.0

ASSETS = [
    {"name": "Core banking platform", "criticality": "critical", "data_held": "Customer accounts and balances", "exposure": "internal",
     "notes": "The system the bank cannot run without."},
    {"name": "Payment switch", "criticality": "critical", "data_held": "Card data and transaction messages", "exposure": "internet_facing",
     "notes": "Connects to card schemes and partner banks."},
    {"name": "Customer records in CRM", "criticality": "high", "data_held": "Names, addresses, KYC documents", "exposure": "vendor_hosted",
     "notes": "Held by a software vendor."},
    {"name": "Email and collaboration", "criticality": "high", "data_held": "Staff mail and shared files", "exposure": "internet_facing",
     "notes": "The usual way in for a phishing attack."},
    {"name": "Backup file server", "criticality": "high", "data_held": "Copies of core systems", "exposure": "internal",
     "notes": "Needed to recover from ransomware."},
]

CONTROLS = [
    ("CTRL-001", "Patch management", "Monthly patching of servers and endpoints.", "implemented", 0.20, 0.15, 0.05, None, 1_200_000),
    ("CTRL-002", "Endpoint detection and response", "Agent on every laptop and server with alerting.", "implemented", 0.20, 0.25, 0.10, None, 3_500_000),
    ("CTRL-003", "MFA for all users", "A second factor for every sign-in, including admins.", "implemented", 0.00, 0.70, 0.00, None, 800_000),
    ("CTRL-004", "Security awareness training", "Yearly training for all staff.", "partial", 0.25, 0.25, 0.00, 0.60, 400_000),
    ("CTRL-005", "Phishing simulation programme", "Monthly simulated phishing emails.", "partial", 0.20, 0.20, 0.00, 0.50, 300_000),
    ("CTRL-006", "Email filtering and DMARC", "Blocks spoofed mail and known bad attachments.", "implemented", 0.30, 0.15, 0.00, None, 600_000),
    ("CTRL-007", "Full-disk encryption", "Encryption on every laptop.", "implemented", 0.00, 0.10, 0.40, None, 500_000),
    ("CTRL-008", "Backup and restore testing", "A restore test every quarter.", "implemented", 0.00, 0.00, 0.60, None, 900_000),
    ("CTRL-009", "Immutable offline backups", "One copy cannot be changed or deleted.", "partial", 0.00, 0.10, 0.40, 0.40, 2_000_000),
    ("CTRL-010", "Network segmentation", "Separates the office network from the core.", "partial", 0.15, 0.30, 0.20, 0.70, 2_500_000),
    ("CTRL-011", "Incident response plan", "A written plan and a yearly exercise.", "implemented", 0.10, 0.20, 0.40, None, 700_000),
    ("CTRL-012", "Privileged access management", "Vaults admin accounts and records their use.", "partial", 0.10, 0.35, 0.20, 0.50, 4_000_000),
    ("CTRL-013", "Data loss prevention", "Blocks customer data leaving the bank.", "not_implemented", 0.00, 0.30, 0.30, None, 3_000_000),
    ("CTRL-014", "Database activity monitoring", "Alerts on unusual reads of customer tables.", "not_implemented", 0.05, 0.20, 0.20, None, 2_200_000),
    ("CTRL-015", "O365 advanced threat protection", "Blocks malicious links and files in mail.", "implemented", 0.45, 0.20, 0.10, None, 1_000_000),
    ("CTRL-016", "Vendor security assessment", "Checks a vendor before and during a contract.", "partial", 0.10, 0.20, 0.10, 0.50, 1_500_000),
    ("CTRL-017", "Third-party uptime monitoring", "Watches vendor service levels.", "implemented", 0.10, 0.10, 0.10, None, 400_000),
    ("CTRL-018", "WAF and DDoS protection", "Filters hostile web traffic.", "implemented", 0.25, 0.20, 0.00, None, 1_800_000),
    ("CTRL-019", "Secure code review and SAST", "Scans new code before release.", "partial", 0.10, 0.20, 0.10, 0.60, 1_100_000),
    ("CTRL-020", "Customer identity verification", "Checks identity before a change or payout.", "implemented", 0.20, 0.30, 0.10, None, 750_000),
]

SCENARIOS = [
    {
        "code": "SCN-01", "name": "Phishing attack - staff credential theft", "status": "approved", "origin": "analyst", "confidence": None,
        "description": "A member of staff gives away a password to a phishing email. The attacker uses it to reach customer data.",
        "tef": [8, 24, 52], "vuln": [0.12, 0.31, 0.58], "primary": [30_000_000, 80_000_000, 250_000_000],
        "secondary": [7_500_000, 12_000_000, 34_000_000],
        "controls": ["CTRL-003", "CTRL-004", "CTRL-005", "CTRL-011", "CTRL-015"],
    },
    {
        "code": "SCN-02", "name": "Ransomware - file server encryption", "status": "in_review", "origin": "analyst", "confidence": None,
        "description": "Malware encrypts shared files and backups, and the bank cannot trade for several days.",
        "tef": [2, 6, 14], "vuln": [0.20, 0.45, 0.70], "primary": [60_000_000, 150_000_000, 400_000_000],
        "secondary": [10_000_000, 25_000_000, 60_000_000],
        "controls": ["CTRL-001", "CTRL-002", "CTRL-007", "CTRL-008", "CTRL-009", "CTRL-010", "CTRL-011"],
    },
    {
        "code": "SCN-03", "name": "Insider data leak - customer records", "status": "draft", "origin": "analyst", "confidence": None,
        "description": "A staff member or contractor copies customer records and releases them.",
        "tef": [3, 9, 20], "vuln": [0.10, 0.25, 0.50], "primary": [40_000_000, 120_000_000, 300_000_000],
        "secondary": [5_000_000, 15_000_000, 40_000_000],
        "controls": ["CTRL-007", "CTRL-012", "CTRL-013", "CTRL-014", "CTRL-020"],
    },
    {
        "code": "SCN-04", "name": "Third-party outage - payment switch", "status": "draft", "origin": "ai_unreviewed", "confidence": "low",
        "description": "A vendor failure stops card payments for more than one day.",
        "tef": [1, 4, 10], "vuln": [0.15, 0.35, 0.60], "primary": [50_000_000, 110_000_000, 250_000_000],
        "secondary": [8_000_000, 18_000_000, 45_000_000],
        "controls": ["CTRL-008", "CTRL-016", "CTRL-017", "CTRL-018", "CTRL-019"],
    },
]

EVIDENCE = [
    ("CBN Cyber Security Framework for banks", "regulator", "Central Bank of Nigeria", 2022,
     "https://www.cbn.gov.ng/", "high"),
    ("IBM Cost of a Data Breach Report", "public_report", "IBM Security", 2025,
     "https://www.ibm.com/reports/data-breach", "high"),
    ("NIST Cybersecurity Framework 2.0", "standard", "NIST", 2024,
     "https://www.nist.gov/cyberframework", "high"),
    ("NG-CERT incident bulletin", "regulator", "Nigeria Computer Emergency Response Team", 2025,
     "https://ngcert.gov.ng/", "medium"),
    ("Internal incident log 2024-2026", "your_data", "Demo Bank", 2026, "", "high"),
]


def _ctx(conn: psycopg.Connection, ids: dict, org_name: str) -> Ctx:
    return Ctx(conn, ids["user_id"], ids["email"], ids.get("name", ""), ids["org_id"], org_name, "admin", False, "")


def seed_demo(conn: psycopg.Connection, org_name: str, email: str, name: str, password: str | None) -> dict:
    """Create the demo organisation if needed, then fill it. Returns counts of what was added."""
    ids = create_org_admin(conn, org_name, email, name, password)
    ids["name"] = name
    set_org(conn, ids["org_id"])
    ctx = _ctx(conn, ids, org_name)
    added = {"controls": 0, "assets": 0, "scenarios": 0, "evidence": 0}

    store.save_settings(ctx, {**store.DEFAULT_SETTINGS, "appetite_annual": APPETITE})
    store.save_context(ctx, {"sector": "Financial services", "size_band": "medium", "countries": "Nigeria",
                             "regulations": "NDPA 2023; CBN Cyber Security Framework; PCI DSS",
                             "crown_jewels": "Core banking platform and payment switch",
                             "notes": "Demo data for the mock-up screens."})

    for a in ASSETS:
        if not conn.execute("SELECT 1 FROM assets WHERE org_id = %s AND name = %s", (ids["org_id"], a["name"])).fetchone():
            store.create_asset(ctx, a)
            added["assets"] += 1

    # All scenarios and controls of the demo live in one project, the way a real assessment does.
    if not conn.execute("SELECT 1 FROM risk_projects WHERE org_id = %s", (ids["org_id"],)).fetchone():
        store.create_risk_project(ctx, "Annual assessment", datetime.date.today().year, APPETITE,
                                  "Demo data: one complete risk assessment.")
    project_id = store.default_project(conn, ids["org_id"])

    for code, cname, desc, status, tef, vuln, lm, coverage, cost in CONTROLS:
        if not conn.execute("SELECT 1 FROM controls WHERE org_id = %s AND project_id = %s AND code = %s",
                            (ids["org_id"], project_id, code)).fetchone():
            store.create_control(ctx, {"code": code, "name": cname, "description": desc, "status": status,
                                       "tef_red": tef, "vuln_red": vuln, "lm_red": lm, "coverage": coverage, "cost": cost},
                                 project_id)
            added["controls"] += 1

    for title, type_, publisher, year, url, reliability in EVIDENCE:
        if not conn.execute("SELECT 1 FROM evidence WHERE org_id = %s AND title = %s", (ids["org_id"], title)).fetchone():
            conn.execute("""INSERT INTO evidence (org_id, title, type, publisher, year, url, reliability, added_by)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                         (ids["org_id"], title, type_, publisher, year, url, reliability, ids["user_id"]))
            added["evidence"] += 1

    control_ids = {r["code"]: str(r["id"]) for r in
                   conn.execute("SELECT id, code FROM controls WHERE org_id = %s AND project_id = %s",
                                (ids["org_id"], project_id)).fetchall()}

    for s in SCENARIOS:
        if conn.execute("SELECT 1 FROM scenarios WHERE org_id = %s AND project_id = %s AND code = %s",
                        (ids["org_id"], project_id, s["code"])).fetchone():
            continue
        saved = store.save_scenario(ctx, {
            "project_id": project_id, "code": s["code"], "name": s["name"], "description": s["description"],
            "tef": s["tef"], "vuln": s["vuln"], "primary": s["primary"], "secondary": s["secondary"],
            "controls": [{"control_id": control_ids[c], "tef_red": None, "vuln_red": None, "lm_red": None, "note": ""}
                         for c in s["controls"]],
        }, None, origin=s["origin"], confidence=s["confidence"])
        store.run_scenario(ctx, saved["id"], None, None, None, None)
        if s["status"] != "draft":
            conn.execute("UPDATE scenarios SET status = %s WHERE id = %s", (s["status"], saved["id"]))
        if s["status"] == "approved":
            conn.execute("""INSERT INTO reviews (org_id, scenario_id, version, reviewer_id, decision, comment, decided_at, valid_until)
                            VALUES (%s, %s, 1, %s, 'approved', 'Demo data: approved for the dashboard.', now(),
                                    (now() + interval '12 months')::date)""", (ids["org_id"], saved["id"], ids["user_id"]))
        added["scenarios"] += 1

    return {**added, "org_id": ids["org_id"], "email": ids["email"], "password_set": password is not None}


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="fairstudio.seed", description="Fill a demo organisation with data.")
    p.add_argument("--org", default=DEMO)
    p.add_argument("--email", default="demo@fairstudio.local")
    p.add_argument("--name", default="Demo Admin")
    p.add_argument("--password-env", help="read the password from this environment variable instead of asking")
    a = p.parse_args(argv)
    if not os.environ.get("DATABASE_URL"):
        sys.exit("DATABASE_URL is not set")
    password = os.environ.get(a.password_env) if a.password_env else None
    try:
        conn = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
    except psycopg.Error as e:
        sys.exit(f"Could not connect to the database.\n{explain_db_error(e)}")
    with conn:
        email = a.email.strip().lower()
        exists = conn.execute("SELECT 1 FROM users WHERE email = %s", (email,)).fetchone()
        if not exists and not password:
            password = getpass.getpass("Password for the demo admin (at least 12 characters): ")
            if password != getpass.getpass("Repeat password: "):
                sys.exit("Passwords do not match")
        try:
            out = seed_demo(conn, a.org, email, a.name, password)
        except ValueError as e:
            sys.exit(str(e))
        conn.commit()
    print(f"Demo data in '{a.org}': {out['scenarios']} scenarios, {out['controls']} controls, {out['assets']} assets, "
          f"{out['evidence']} evidence records. Sign in as {out['email']}.")


if __name__ == "__main__":
    main()
