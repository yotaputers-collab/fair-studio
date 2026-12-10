"""A small starting catalogue of NIST SP 800-53 Rev 5 controls, with a starting FAIR effect.

The reductions are a starting point only. They say how much of the risk a control usually removes:
fewer attempts, fewer successes, and a smaller loss. A person reviews and edits every one before it is
added to the control library. The catalogue is bundled with the app, so it needs no network call.
"""
from __future__ import annotations

import re

# id, name, family, tags, tef_red, vuln_red, lm_red, why
_CATALOG: tuple[dict, ...] = (
    {"id": "AC-2", "name": "Account Management", "family": "Access control",
     "tags": ("account", "credential", "insider", "phishing", "password", "user", "login"),
     "tef_red": 0.05, "vuln_red": 0.15, "lm_red": 0.10,
     "why": "Unused and shared accounts are removed, so there are fewer ways in."},
    {"id": "AC-3", "name": "Access Enforcement", "family": "Access control",
     "tags": ("access", "privilege", "permission", "admin"),
     "tef_red": 0.0, "vuln_red": 0.15, "lm_red": 0.10,
     "why": "Only the roles that need access can reach the data."},
    {"id": "AC-4", "name": "Information Flow Enforcement", "family": "Access control",
     "tags": ("data", "exfiltration", "leak", "transfer"),
     "tef_red": 0.0, "vuln_red": 0.05, "lm_red": 0.10,
     "why": "Data cannot leave the places where it should stay."},
    {"id": "AC-6", "name": "Least Privilege", "family": "Access control",
     "tags": ("privilege", "admin", "insider", "access"),
     "tef_red": 0.0, "vuln_red": 0.15, "lm_red": 0.15,
     "why": "A stolen account can do less damage when it has few rights."},
    {"id": "AT-2", "name": "Security Awareness Training", "family": "Awareness and training",
     "tags": ("phishing", "staff", "social", "email", "employee", "human"),
     "tef_red": 0.15, "vuln_red": 0.10, "lm_red": 0.0,
     "why": "Trained staff report bad messages and click fewer of them."},
    {"id": "AU-2", "name": "Event Logging", "family": "Audit and accountability",
     "tags": ("detection", "log", "monitor", "audit"),
     "tef_red": 0.05, "vuln_red": 0.10, "lm_red": 0.05,
     "why": "An attack in progress is seen sooner, so it lasts less time."},
    {"id": "CA-7", "name": "Continuous Monitoring", "family": "Assessment, authorization and monitoring",
     "tags": ("detection", "monitor", "control", "drift"),
     "tef_red": 0.05, "vuln_red": 0.10, "lm_red": 0.05,
     "why": "Controls that stop working are found before an attack finds them."},
    {"id": "CM-2", "name": "Baseline Configuration", "family": "Configuration management",
     "tags": ("server", "config", "system", "misconfiguration"),
     "tef_red": 0.0, "vuln_red": 0.10, "lm_red": 0.0,
     "why": "Systems start from a known safe setup, so fewer holes stay open."},
    {"id": "CM-6", "name": "Configuration Settings", "family": "Configuration management",
     "tags": ("config", "server", "misconfiguration", "hardening"),
     "tef_red": 0.0, "vuln_red": 0.10, "lm_red": 0.0,
     "why": "Weak default settings are changed before an attacker uses them."},
    {"id": "CP-9", "name": "System Backup", "family": "Contingency planning",
     "tags": ("ransomware", "backup", "outage", "availability", "downtime", "disaster"),
     "tef_red": 0.0, "vuln_red": 0.0, "lm_red": 0.20,
     "why": "Systems come back from a copy, so the loss from a bad day is smaller."},
    {"id": "IA-2", "name": "Identification and Authentication", "family": "Identification and authentication",
     "tags": ("mfa", "credential", "phishing", "password", "login", "account", "authentication"),
     "tef_red": 0.0, "vuln_red": 0.45, "lm_red": 0.10,
     "why": "A second sign-in step stops most stolen passwords from working."},
    {"id": "IA-5", "name": "Authenticator Management", "family": "Identification and authentication",
     "tags": ("password", "credential", "login", "authentication"),
     "tef_red": 0.0, "vuln_red": 0.20, "lm_red": 0.05,
     "why": "Strong, unique passwords are harder to guess and to reuse."},
    {"id": "IR-4", "name": "Incident Handling", "family": "Incident response",
     "tags": ("incident", "breach", "response", "containment"),
     "tef_red": 0.0, "vuln_red": 0.0, "lm_red": 0.15,
     "why": "A practised response contains an incident sooner and costs less."},
    {"id": "PE-3", "name": "Physical Access Control", "family": "Physical and environmental protection",
     "tags": ("physical", "office", "site", "theft", "device"),
     "tef_red": 0.0, "vuln_red": 0.10, "lm_red": 0.0,
     "why": "Only allowed people reach the equipment."},
    {"id": "PT-2", "name": "Authority to Collect", "family": "Personally identifiable information processing",
     "tags": ("privacy", "personal", "data", "regulator", "gdpr", "ndpa"),
     "tef_red": 0.0, "vuln_red": 0.0, "lm_red": 0.10,
     "why": "Less personal data is held, so a breach costs less to answer."},
    {"id": "RA-5", "name": "Vulnerability Monitoring and Scanning", "family": "Risk assessment",
     "tags": ("vulnerability", "exploit", "patch", "scan", "web", "application"),
     "tef_red": 0.05, "vuln_red": 0.25, "lm_red": 0.0,
     "why": "Known holes are found and closed before an attacker uses them."},
    {"id": "SC-7", "name": "Boundary Protection", "family": "System and communications protection",
     "tags": ("firewall", "network", "ddos", "external", "internet", "boundary"),
     "tef_red": 0.20, "vuln_red": 0.10, "lm_red": 0.0,
     "why": "Fewer attempts reach the systems that matter."},
    {"id": "SC-8", "name": "Transmission Confidentiality and Integrity", "family": "System and communications protection",
     "tags": ("encryption", "network", "traffic", "intercept"),
     "tef_red": 0.0, "vuln_red": 0.10, "lm_red": 0.10,
     "why": "Traffic in transit cannot be read or changed."},
    {"id": "SC-13", "name": "Cryptographic Protection", "family": "System and communications protection",
     "tags": ("encryption", "crypto", "certificate", "key"),
     "tef_red": 0.0, "vuln_red": 0.10, "lm_red": 0.10,
     "why": "Data stays unreadable without the right key."},
    {"id": "SC-28", "name": "Protection of Information at Rest", "family": "System and communications protection",
     "tags": ("data", "database", "storage", "disk", "at rest"),
     "tef_red": 0.0, "vuln_red": 0.0, "lm_red": 0.15,
     "why": "Stolen files and disks are useless without the key."},
    {"id": "SI-2", "name": "Flaw Remediation", "family": "System and information integrity",
     "tags": ("patch", "update", "vulnerability", "exploit"),
     "tef_red": 0.05, "vuln_red": 0.20, "lm_red": 0.0,
     "why": "Fixes are applied quickly, so fewer attacks work."},
    {"id": "SI-3", "name": "Malicious Code Protection", "family": "System and information integrity",
     "tags": ("malware", "ransomware", "virus", "phishing", "attachment"),
     "tef_red": 0.10, "vuln_red": 0.20, "lm_red": 0.05,
     "why": "Bad files are stopped before they run."},
    {"id": "SI-4", "name": "System Monitoring", "family": "System and information integrity",
     "tags": ("detection", "monitor", "alert", "anomaly"),
     "tef_red": 0.05, "vuln_red": 0.10, "lm_red": 0.05,
     "why": "Odd activity is seen and answered early."},
    {"id": "SI-7", "name": "Software, Firmware, and Information Integrity", "family": "System and information integrity",
     "tags": ("integrity", "tamper", "software", "update"),
     "tef_red": 0.0, "vuln_red": 0.10, "lm_red": 0.05,
     "why": "Changed files and programs are found at once."},
    {"id": "SR-3", "name": "Supply Chain Controls", "family": "Supply chain risk management",
     "tags": ("vendor", "third party", "supplier", "supply", "outsourced"),
     "tef_red": 0.05, "vuln_red": 0.10, "lm_red": 0.05,
     "why": "Vendors must meet the same rules, so their failures hurt less."},
)

ORDER = {c["id"]: i for i, c in enumerate(_CATALOG)}


def _public(c: dict) -> dict:
    return {"id": c["id"], "name": c["name"], "family": c["family"], "tef_red": c["tef_red"],
            "vuln_red": c["vuln_red"], "lm_red": c["lm_red"], "why": c["why"]}


def get(control_id: str) -> dict | None:
    """One catalogue entry by its NIST identifier, for example IA-2."""
    wanted = control_id.strip().upper()
    for c in _CATALOG:
        if c["id"] == wanted:
            return _public(c)
    return None


def pick(text: str = "", limit: int = 8) -> list[dict]:
    """The entries whose tags match the words in the text, then the most common ones, up to the limit."""
    words = set(re.findall(r"[a-z0-9-]+", text.lower()))
    scored = sorted(_CATALOG, key=lambda c: (-len(words & set(c["tags"])), ORDER[c["id"]]))
    return [_public(c) for c in scored[:max(1, limit)]]


def catalog() -> list[dict]:
    return [_public(c) for c in _CATALOG]
