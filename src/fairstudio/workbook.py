"""Read the setup workbook (.xlsx) and turn it into a preview.

The reader is tolerant: it looks for a header row and matches labels by words. It never guesses a missing range.
A row that cannot be read is kept in the preview with status "check" and a plain reason. Nothing is imported here.

Sheets it understands:
  Executive_Dashboard  a label with "appetite" and a number; "iterations"; "distribution"
  Risk_Register        one risk per row; optional TEF / vulnerability / primary / secondary ranges
  SCN_01 .. SCN_04     one FAIR scenario per sheet: labels for the four factors and three numbers
  Control_Library      one control per row: code, name, status, three reductions, coverage, cost
"""
from __future__ import annotations

import base64
import io
import re
from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook

MAX_BYTES = 10 * 1024 * 1024
FACTORS = ("tef", "vuln", "primary", "secondary")
FACTOR_WORDS = {
    "tef": ("tef", "frequency", "attempt"),
    "vuln": ("vuln", "vulnerab", "success"),
    "primary": ("primary", "direct"),
    "secondary": ("secondary", "knock", "indirect"),
}
POS_WORDS = {"min": ("min", "low"), "likely": ("likely", "mid"), "max": ("max", "high")}
STATUSES = ("implemented", "partial", "not_implemented")


class WorkbookError(ValueError):
    """The upload is not a workbook this app can read. The message is shown to the person."""


def decode_file(content_base64: str) -> bytes:
    try:
        raw = base64.b64decode(content_base64, validate=True)
    except (ValueError, TypeError):
        raise WorkbookError("The file content is not valid base64.")
    if not raw:
        raise WorkbookError("The file is empty.")
    if len(raw) > MAX_BYTES:
        raise WorkbookError("The file is larger than 10 MB.")
    return raw


def _norm(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = _text(value).replace("₦", "").replace("$", "").replace(",", "").replace("_", "").replace(" ", "")
    m = re.fullmatch(r"(-?\d*\.?\d+)([kmb])?", s.lower())
    if not m:
        return None
    return float(m.group(1)) * {"k": 1e3, "m": 1e6, "b": 1e9}.get(m.group(2) or "", 1)


def _fraction(value: object) -> float | None:
    """A share from 0 to 1. A value above 1 is read as a percentage, so 40 and 40% both give 0.4."""
    text = _text(value)
    n = _number(text.replace("%", ""))
    if n is None:
        return None
    if "%" in text or n > 1:
        n /= 100
    return min(max(n, 0.0), 1.0)


def _status(value: object) -> str:
    s = _norm(value)
    if "partial" in s or "partly" in s or "half" in s:
        return "partial"
    if "not" in s or s.startswith("no") or "planned" in s or "missing" in s:
        return "not_implemented"
    if "implement" in s or "in place" in s or "live" in s or "active" in s or s == "yes":
        return "implemented"
    return "not_implemented"


def _factor_in(text: str) -> str | None:
    for factor, words in FACTOR_WORDS.items():
        if any(w in text for w in words):
            return factor
    return None


def _sheet(workbook, *words: str):
    for ws in workbook.worksheets:
        name = _norm(ws.title)
        if any(w in name for w in words):
            return ws
    return None


def _rows(ws) -> list[list[Any]]:
    return [list(r) for r in ws.iter_rows(values_only=True)]


def _cell(row: list[Any], index: int | None) -> Any:
    return row[index] if index is not None and index < len(row) else None


ITEMS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("code", ("code", "id", "ref", "reference")),
    ("description", ("description", "detail", "note")),
    ("asset", ("asset", "system", "application")),
    ("status", ("status", "state")),
    ("coverage", ("coverage", "share in place")),
    ("cost", ("cost", "price", "spend")),
    ("name", ("name", "risk", "scenario", "control", "title")),
)
ITEM_PATTERNS = {key: re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b") for key, words in ITEMS}


def _header(rows: list[list[Any]], need: tuple[str, ...] = ("name",)) -> tuple[int, dict[str, int]] | None:
    """The first row in the top 30 that looks like a table header and has every needed column."""
    for i, row in enumerate(rows[:30]):
        cells = [_norm(c) for c in row]
        if sum(1 for c in cells if c) < 2:
            continue
        found: dict[str, int] = {}
        for j, cell in enumerate(cells):
            if not cell:
                continue
            for key, _ in ITEMS:
                if key in found:
                    continue
                if ITEM_PATTERNS[key].search(cell):
                    found[key] = j
                    break  # one cell maps to one field; a more specific key wins by order
        if all(k in found for k in need):
            return i, found
    return None


RED_WORDS = ("reduction", "reduce", "removed", "removes", "fewer", "smaller", "cut")


def _reduction_columns(header: list[Any]) -> dict[str, int]:
    """Control effect columns, for example "TEF reduction" or "Fewer attempts"."""
    out: dict[str, int] = {}
    for j, value in enumerate(header):
        text = _norm(value)
        if not text or not any(w in text for w in RED_WORDS):
            continue
        if any(w in text for w in ("vuln", "vulnerab", "success")):
            key = "vuln_red"
        elif any(w in text for w in ("loss", "lm")):
            key = "lm_red"
        elif any(w in text for w in ("tef", "frequency", "attempt")):
            key = "tef_red"
        else:
            continue
        out.setdefault(key, j)
    return out


def _range_columns(header: list[Any]) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    for j, value in enumerate(header):
        text = _norm(value)
        if not text:
            continue
        factor = _factor_in(text)
        pos = next((p for p, words in POS_WORDS.items() if any(re.search(rf"\b{w}\b", text) for w in words)), None)
        if factor and pos and (factor, pos) not in out:
            out[(factor, pos)] = j
    return out


def _range_from(row: list[Any], cols: dict[tuple[str, str], int], factor: str) -> list[float] | None:
    values = []
    for pos in ("min", "likely", "max"):
        n = _number(_cell(row, cols.get((factor, pos))))
        if n is None:
            return None
        if factor == "vuln" and n > 1:
            n /= 100
        values.append(n)
    if all(v >= 0 for v in values) and values[0] <= values[1] <= values[2]:
        return values
    return None


def _read_settings(workbook) -> tuple[dict, list[dict]]:
    ws = _sheet(workbook, "executive", "dashboard")
    if ws is None:
        return {}, [_row("Executive_Dashboard", None, "setting", "check", "Sheet not found. The current settings stay as they are.")]
    out: dict[str, Any] = {}
    notes: list[dict] = []
    for i, row in enumerate(_rows(ws), start=1):
        for j, value in enumerate(row):
            label = _norm(value)
            if not label:
                continue
            if "appetite" in label:
                n = next((_number(v) for v in row[j + 1:] if _number(v) is not None and _number(v) > 0), None)
                if n is not None:
                    out["appetite_annual"] = n
                    notes.append(_row(ws.title, i, "setting", "ok", f"Risk appetite ₦{n:,.0f} a year."))
            elif "iteration" in label or "simulation" in label:
                n = next((_number(v) for v in row[j + 1:] if _number(v) is not None), None)
                if n is not None and n >= 100:
                    out["iterations"] = int(n)
                    notes.append(_row(ws.title, i, "setting", "ok", f"Simulated years: {int(n):,}."))
            elif "distribution" in label:
                v = next((_text(x) for x in row[j + 1:] if _norm(x) in ("triangular", "pert", "uniform")), "")
                if v:
                    out["distribution"] = _norm(v)
                    notes.append(_row(ws.title, i, "setting", "ok", f"Distribution: {_norm(v)}."))
    if not out:
        notes.append(_row(ws.title, None, "setting", "check", "No appetite, iterations or distribution label was found."))
    return out, notes


def _row(sheet: str, row_no: int | None, kind: str, status: str, message: str, payload: dict | None = None) -> dict:
    return {"sheet": sheet, "row_no": row_no, "kind": kind, "status": status, "message": message,
            "payload": payload or {}}


def _read_controls(workbook) -> tuple[list[dict], list[dict]]:
    ws = _sheet(workbook, "control")
    if ws is None:
        return [], [_row("Control_Library", None, "control", "check", "Sheet not found. No controls will be added.")]
    rows = _rows(ws)
    head = _header(rows, ("name",))
    if not head:
        return [], [_row(ws.title, None, "control", "check", "No table header found. No controls will be added.")]
    idx, cols = head
    rcols = _reduction_columns(rows[idx])
    out: list[dict] = []
    notes: list[dict] = []
    for i, row in enumerate(rows[idx + 1:], start=idx + 2):
        name = _text(_cell(row, cols.get("name")))
        if not name:
            continue
        code = _text(_cell(row, cols.get("code")))
        if not code:
            notes.append(_row(ws.title, i, "control", "check", f"{name}: no control code. Add one in the sheet."))
            continue
        item = {"code": code[:40], "name": name[:200],
                "description": _text(_cell(row, cols.get("description")))[:1000],
                "status": _status(_cell(row, cols.get("status"))),
                "tef_red": _fraction(_cell(row, rcols.get("tef_red"))) or 0.0,
                "vuln_red": _fraction(_cell(row, rcols.get("vuln_red"))) or 0.0,
                "lm_red": _fraction(_cell(row, rcols.get("lm_red"))) or 0.0,
                "coverage": _fraction(_cell(row, cols.get("coverage"))),
                "cost": _number(_cell(row, cols.get("cost")))}
        out.append(item)
        notes.append(_row(ws.title, i, "control", "ok", f"{code} {name} becomes a library control.", item))
    return out, notes


def _read_register(workbook) -> tuple[list[dict], list[dict]]:
    ws = _sheet(workbook, "register")
    if ws is None:
        return [], [_row("Risk_Register", None, "scenario", "check", "Sheet not found. No scenarios will be added from it.")]
    rows = _rows(ws)
    head = _header(rows, ("name",))
    if not head:
        return [], [_row(ws.title, None, "scenario", "check", "No table header found. No scenarios will be added.")]
    idx, cols = head
    rcols = _range_columns(rows[idx])
    out: list[dict] = []
    notes: list[dict] = []
    for i, row in enumerate(rows[idx + 1:], start=idx + 2):
        name = _text(_cell(row, cols.get("name")))
        if not name:
            continue
        ranges = {f: _range_from(row, rcols, f) for f in FACTORS}
        found = {f: v for f, v in ranges.items() if v is not None}
        item = {"code": _text(_cell(row, cols.get("code")))[:40], "name": name[:200],
                "description": _text(_cell(row, cols.get("description")))[:2000],
                "asset": _text(_cell(row, cols.get("asset")))[:200], "ranges": found,
                "source": ws.title, "row_no": i}
        out.append(item)
        missing = [f for f in FACTORS if f not in found]
        notes.append(_row(ws.title, i, "scenario", "ok" if not missing else "check",
                          f"{item['code'] or name} becomes a draft scenario." if not missing
                          else f"{item['code'] or name}: no {', '.join(missing)} range in the register. A SCN sheet can fill it.",
                          {"code": item["code"], "name": name}))
    return out, notes


def _read_scn(workbook) -> tuple[list[dict], list[dict]]:
    out: list[dict] = []
    notes: list[dict] = []
    for ws in workbook.worksheets:
        key = re.sub(r"[^a-z0-9]", "", ws.title.lower())
        m = re.fullmatch(r"scn0*(\d+)", key)
        if not m:
            continue
        code = f"SCN-{int(m.group(1)):02d}"
        rows = _rows(ws)
        ranges: dict[str, list[float]] = {}
        name = ""
        for i, row in enumerate(rows, start=1):
            texts = [_norm(c) for c in row]
            for j, text in enumerate(texts[:3]):
                if not text:
                    continue
                if "scenario" in text and not name:
                    name = next((_text(x) for x in row[j + 1:] if _text(x) and _norm(x) != text), "")[:200]
                factor = _factor_in(text)
                if factor and factor not in ranges:
                    values: list[float] = []
                    for value in row[j + 1:]:
                        n = _number(value)
                        if n is None:
                            continue
                        if factor == "vuln" and n > 1:
                            n /= 100
                        values.append(n)
                        if len(values) == 3:
                            break
                    if len(values) == 3 and values[0] <= values[1] <= values[2]:
                        ranges[factor] = values
        item = {"code": code, "name": name or ws.title[:200], "description": "", "asset": "",
                "ranges": ranges, "source": ws.title, "row_no": None}
        out.append(item)
        missing = [f for f in FACTORS if f not in ranges]
        notes.append(_row(ws.title, None, "scenario", "ok" if not missing else "check",
                          f"{code} {item['name']} fills four ranges." if not missing
                          else f"{code}: no {', '.join(missing)} label with three numbers was found.",
                          {"code": code, "name": item["name"]}))
    return out, notes


def preview_workbook(raw: bytes) -> dict:
    """Read the file and return the preview the page shows. No database, no change to any data."""
    try:
        workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception:
        raise WorkbookError("That file is not a readable .xlsx workbook.")
    try:
        settings, setting_rows = _read_settings(workbook)
        controls, control_rows = _read_controls(workbook)
        register, register_rows = _read_register(workbook)
        scn, scn_rows = _read_scn(workbook)
        sheets = [{"name": ws.title, "rows": ws.max_row or 0} for ws in workbook.worksheets]
    finally:
        workbook.close()

    scenarios = register
    by_code = {s["code"]: s for s in scenarios if s["code"]}
    for extra in scn:
        target = by_code.get(extra["code"])
        if target:
            target["ranges"].update(extra["ranges"])
            if extra["name"] and not target["name"]:
                target["name"] = extra["name"]
        else:
            scenarios.append(extra)
    scenarios.sort(key=lambda s: (s.get("code") or "zzz", s.get("name") or ""))

    rows = setting_rows + control_rows + register_rows + scn_rows
    tidy: list[str] = []
    if not settings:
        tidy.append("The current organisation settings stay as they are.")
    merged = [s for s in scenarios if len(s.get("ranges", {})) == 4]
    partial = [s for s in scenarios if len(s.get("ranges", {})) < 4]
    if partial:
        tidy.append(f"{len(partial)} scenario(s) still need a range. They are not imported until a person adds the numbers.")
    if not controls:
        tidy.append("No controls were found. You can add them later in the control library.")
    checks = sum(1 for r in rows if r["status"] == "check")
    return {
        "settings": settings,
        "controls": controls,
        "scenarios": scenarios,
        "rows": rows,
        "sheets": sheets,
        "tidy": tidy,
        "counts": {"controls": len(controls), "scenarios": len(scenarios), "ready": len(merged), "checks": checks},
    }
