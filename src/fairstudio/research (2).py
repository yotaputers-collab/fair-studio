"""Turns researched data points into a three-point estimate, with the basis kept attached.

The model finds and reads sources and extracts figures. THIS module does the arithmetic, so numbers are never
invented by the model and the same evidence always gives the same range. Rules (defaults, adjustable per organisation):
  min    = lowest reported low value        max = highest reported high value
  likely = weighted median of the values (weight = reliability x geography x recency)
  confidence: high = 3+ publishers incl. a local or own-data source; medium = 2+ publishers; low = one publisher
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

from .agent.llm import BasisItem
from .engine import Range3

Kind = Literal["tef", "vuln", "primary", "secondary"]
RELIABILITY_W = {"high": 3.0, "medium": 2.0, "low": 1.0}
GEOGRAPHY_W = {"NG": 2.0, "regional": 1.5, "global": 1.0}


@dataclass(frozen=True)
class DataPoint:
    value: float
    source_title: str
    publisher: str
    source_type: str          # your_data | public | regulator | standard | expert
    url: str
    retrieved_at: str         # ISO date
    note: str                 # what the source says, in the agent's own words
    published_year: int | None = None
    geography: str = "global"  # NG | regional | global
    reliability: str = "medium"
    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class Derived:
    status: str               # ok | insufficient
    range: Range3 | None
    confidence: str
    basis: list[BasisItem]
    gaps: list[str]
    method: str


class SearchProvider(Protocol):
    def search(self, query: str) -> list[dict]: ...   # [{title, url, snippet}]
    def fetch(self, url: str) -> str: ...


def _recency_w(year: int | None, today: date) -> tuple[float, int | None]:
    if year is None:
        return 0.8, None
    age = max(0, today.year - year)
    return (1.0 if age <= 1 else 0.8 if age <= 3 else 0.5), age


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights))
    half = sum(weights) / 2
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= half:
            return v
    return pairs[-1][0]


def derive_three_point(points: list[DataPoint], kind: Kind, today: date | None = None) -> Derived:
    today = today or date.today()
    for p in points:
        for x in (p.value, p.low, p.high):
            if x is None:
                continue
            if x < 0 or (kind == "vuln" and x > 1):
                raise ValueError(f"{kind}: value {x} is out of range")
    gaps: list[str] = []
    if not points:
        return Derived("insufficient", None, "low", [], ["no sources found"], "none")
    if len(points) == 1 and points[0].low is None and points[0].high is None:
        return Derived("insufficient", None, "low", _basis(points), ["one figure only: need a second source or a reported range"], "none")

    lows = [p.low if p.low is not None else p.value for p in points]
    highs = [p.high if p.high is not None else p.value for p in points]
    weights, ages = [], []
    for p in points:
        rw, age = _recency_w(p.published_year, today)
        weights.append(RELIABILITY_W.get(p.reliability, 2.0) * GEOGRAPHY_W.get(p.geography, 1.0) * rw)
        ages.append(age)
    lo, hi = min(lows), max(highs)
    likely = min(max(weighted_median([p.value for p in points], weights), lo), hi)

    publishers = {p.publisher.strip().lower() for p in points}
    local = any(p.geography == "NG" or p.source_type == "your_data" for p in points)
    confidence = "high" if len(publishers) >= 3 and local else "medium" if len(publishers) >= 2 else "low"
    if not any(p.source_type == "your_data" for p in points):
        gaps.append("no internal data")
    if not any(p.geography == "NG" for p in points):
        gaps.append("no Nigeria-specific source")
    known = [a for a in ages if a is not None]
    if known and max(known) > 3:
        gaps.append(f"oldest source is {max(known)} years old")
    if len(publishers) < 2:
        gaps.append("single publisher")
    return Derived("ok", Range3(lo, likely, hi), confidence, _basis(points), gaps,
                   "min/max from reported lows/highs; likely = weighted median (reliability x geography x recency)")


def _basis(points: list[DataPoint]) -> list[BasisItem]:
    return [BasisItem(p.source_type, f"{p.source_title} ({p.publisher}{', ' + str(p.published_year) if p.published_year else ''})",
                      p.note, p.url, p.retrieved_at) for p in points]
