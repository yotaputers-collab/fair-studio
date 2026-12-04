"""FAIR Monte Carlo engine. Pure maths, no AI, no database: same inputs and seed give the same result.

Formulas follow the Static_Mortgage_Bank workbook:
  controls combine as   1 - prod(1 - r_i)   (separately for TEF, Vulnerability, Loss Magnitude)
  TEF_adj  = TEF  * (1 - tef_red)
  Vuln_adj = Vuln * (1 - vuln_red)
  LEF      = TEF_adj * Vuln_adj
  Loss_adj = (Primary + Secondary) * (1 - lm_red)
  Annual   = LEF * Loss_adj
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal

import numpy as np

Dist = Literal["uniform", "triangular", "pert"]
ENGINE_VERSION = "0.1.0"


@dataclass(frozen=True)
class Range3:
    min: float
    likely: float
    max: float

    def __post_init__(self) -> None:
        if not (self.min <= self.likely <= self.max):
            raise ValueError(f"need min <= likely <= max, got {self.min}, {self.likely}, {self.max}")


@dataclass(frozen=True)
class Control:
    id: str
    name: str
    tef_red: float = 0.0
    vuln_red: float = 0.0
    lm_red: float = 0.0
    implemented: bool = False
    coverage: float = 1.0  # share of the estate the control covers; scales its reductions

    @classmethod
    def from_status(cls, id: str, name: str, tef_red: float, vuln_red: float, lm_red: float,
                    status: str, partial_coverage: float = 0.5) -> "Control":
        """status: 'Implemented' | 'Partial' | anything else = not implemented. The workbook counts Partial as 0.5."""
        st = status.strip().lower()
        if st == "implemented":
            return cls(id, name, tef_red, vuln_red, lm_red, True, 1.0)
        if st == "partial":
            return cls(id, name, tef_red, vuln_red, lm_red, True, partial_coverage)
        return cls(id, name, tef_red, vuln_red, lm_red, False, 1.0)

    def full_reductions(self) -> tuple[float, float, float]:
        """Effect if the control were fully in place (used for the 'proposed' case)."""
        return self.tef_red, self.vuln_red, self.lm_red

    def reductions(self) -> tuple[float, float, float]:
        c = self.coverage
        return self.tef_red * c, self.vuln_red * c, self.lm_red * c


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    tef: Range3
    vuln: Range3
    primary: Range3
    secondary: Range3
    controls: tuple[Control, ...] = ()

    def __post_init__(self) -> None:
        if self.tef.min < 0 or self.primary.min < 0 or self.secondary.min < 0:
            raise ValueError("frequencies and losses cannot be negative")
        if self.vuln.min < 0 or self.vuln.max > 1:
            raise ValueError("vulnerability must be between 0 and 1")


def combine_reductions(reductions: Iterable[float]) -> float:
    remaining = 1.0
    for r in reductions:
        if not 0.0 <= r <= 1.0:
            raise ValueError(f"reduction must be between 0 and 1, got {r}")
        remaining *= 1.0 - r
    return 1.0 - remaining


def reductions_for(controls: Iterable[Control], case: str | Iterable[str]) -> tuple[float, float, float]:
    """Combined (tef, vuln, lm) reductions.
    case: 'inherent' (none) | 'current' (implemented, scaled by coverage) | 'proposed' (all controls at FULL effect,
    as in the workbook) | iterable of control ids added to the implemented ones (a what-if, new ones at full effect)."""
    controls = tuple(controls)
    if case == "inherent":
        chosen: tuple[Control, ...] = ()
    elif case == "current":
        chosen = tuple(c for c in controls if c.implemented)
    elif case == "proposed":
        return _combine_all([c.full_reductions() for c in controls])
    else:
        extra = set(case)
        rs = [c.reductions() if c.implemented else c.full_reductions()
              for c in controls if c.implemented or c.id in extra]
        return _combine_all(rs)
    return _combine_all([c.reductions() for c in chosen])


def _combine_all(rs: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    return (combine_reductions(r[0] for r in rs), combine_reductions(r[1] for r in rs), combine_reductions(r[2] for r in rs))


def sample(r: Range3, n: int, rng: np.random.Generator, dist: Dist) -> np.ndarray:
    lo, m, hi = r.min, r.likely, r.max
    if hi == lo:
        return np.full(n, lo, dtype=float)
    if dist == "uniform":  # what the workbook does: 'likely' is not used
        return rng.uniform(lo, hi, n)
    if dist == "triangular":
        return rng.triangular(lo, m, hi, n)
    if dist == "pert":
        a = 1 + 4 * (m - lo) / (hi - lo)
        b = 1 + 4 * (hi - m) / (hi - lo)
        return lo + (hi - lo) * rng.beta(a, b, n)
    raise ValueError(f"unknown distribution {dist}")


@dataclass(frozen=True)
class Draws:
    tef: np.ndarray
    vuln: np.ndarray
    primary: np.ndarray
    secondary: np.ndarray


def draw(s: Scenario, n: int, seed: int | None = None, dist: Dist = "triangular") -> Draws:
    rng = np.random.default_rng(seed)
    return Draws(
        sample(s.tef, n, rng, dist),
        sample(s.vuln, n, rng, dist),
        sample(s.primary, n, rng, dist),
        sample(s.secondary, n, rng, dist),
    )


def annual_losses(d: Draws, tef_red: float = 0.0, vuln_red: float = 0.0, lm_red: float = 0.0) -> np.ndarray:
    lef = d.tef * (1 - tef_red) * d.vuln * (1 - vuln_red)
    return lef * (d.primary + d.secondary) * (1 - lm_red)


@dataclass(frozen=True)
class Result:
    losses: np.ndarray

    @property
    def mean(self) -> float: return float(self.losses.mean())
    @property
    def p50(self) -> float: return float(np.percentile(self.losses, 50))
    @property
    def p90(self) -> float: return float(np.percentile(self.losses, 90))
    @property
    def p95(self) -> float: return float(np.percentile(self.losses, 95))
    @property
    def max(self) -> float: return float(self.losses.max())

    def prob_exceed(self, threshold: float) -> float:
        return float((self.losses > threshold).mean())

    def exceedance_curve(self, points: int = 50) -> list[tuple[float, float]]:
        xs = np.linspace(0, self.max, points)
        return [(float(x), self.prob_exceed(x)) for x in xs]

    def summary(self, appetite: float | None = None) -> dict:
        out = {"mean": self.mean, "p50": self.p50, "p90": self.p90, "p95": self.p95, "max": self.max, "n": len(self.losses)}
        if appetite is not None:
            out["appetite"] = appetite
            out["prob_exceed_appetite"] = self.prob_exceed(appetite)
        return out


def simulate(s: Scenario, n: int = 10_000, seed: int | None = None, dist: Dist = "triangular",
             cases: Iterable[str] = ("inherent", "current", "proposed")) -> dict[str, Result]:
    """All cases share the same random draws, so differences between them are due to controls alone."""
    d = draw(s, n, seed, dist)
    return {c: Result(annual_losses(d, *reductions_for(s.controls, c))) for c in cases}


def sensitivity(d: Draws, losses: np.ndarray) -> dict[str, float]:
    """Absolute Spearman rank correlation of each input with the annual loss (0 to 1)."""
    def ranks(x: np.ndarray) -> np.ndarray:
        return np.argsort(np.argsort(x)).astype(float)
    ly = ranks(losses)
    return {
        name: float(abs(np.corrcoef(ranks(x), ly)[0, 1]))
        for name, x in (("tef", d.tef), ("vuln", d.vuln), ("primary", d.primary), ("secondary", d.secondary))
    }
