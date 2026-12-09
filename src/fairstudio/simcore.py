"""Shared simulation routines used by /simulate, saved scenario runs and the dashboard."""
from __future__ import annotations

import secrets
from typing import Any, Iterable

import numpy as np

from .engine import (ENGINE_VERSION, Control, Range3, Result, Scenario, annual_losses, draw, reductions_for, sensitivity)

CASES = ("inherent", "current", "proposed")


def to_engine(s: dict[str, Any]) -> Scenario:
    return Scenario(s["id"], s["name"], Range3(*s["tef"]), Range3(*s["vuln"]), Range3(*s["primary"]), Range3(*s["secondary"]),
                    tuple(Control(**c) for c in s.get("controls", [])))


def run(s: dict[str, Any], n: int, seed: int | None, dist: str, appetite: float | None = None,
        cases: Iterable[str] = CASES) -> dict[str, Any]:
    """Same output as the /simulate endpoint."""
    scenario = to_engine(s)
    seed = seed if seed is not None else secrets.randbelow(2**31)
    d = draw(scenario, n, seed, dist)  # type: ignore[arg-type]
    results = {c: Result(annual_losses(d, *reductions_for(scenario.controls, c))) for c in cases}
    out: dict[str, Any] = {"engine_version": ENGINE_VERSION, "distribution": dist, "n": n, "seed": seed,
                           "results": {c: r.summary(appetite) for c, r in results.items()}}
    if "current" in results:
        out["exceedance_current"] = results["current"].exceedance_curve(40)
        out["sensitivity_current"] = sensitivity(d, results["current"].losses)
    return out


def losses(s: dict[str, Any], n: int, seed: int, dist: str) -> dict[str, np.ndarray]:
    scenario = to_engine(s)
    d = draw(scenario, n, seed, dist)  # type: ignore[arg-type]
    return {c: annual_losses(d, *reductions_for(scenario.controls, c)) for c in CASES}
