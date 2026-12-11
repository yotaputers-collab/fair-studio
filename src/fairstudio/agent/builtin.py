"""Built-in tools. Reads run directly; writes are applied only after approval."""
from __future__ import annotations

from ..engine import Control, Range3, Scenario, simulate
from .harness import Actor
from .tools import Tool, ToolRegistry


def _simulate(actor: Actor, scenario: dict, n: int = 5000, seed: int | None = None, dist: str = "pert") -> dict:
    s = Scenario(scenario["id"], scenario["name"], *(Range3(*scenario[k]) for k in ("tef", "vuln", "primary", "secondary")),
                 controls=tuple(Control(**c) for c in scenario.get("controls", [])))
    return {case: r.summary() for case, r in simulate(s, n, seed, dist).items()}


def default_registry(apply_input_change=lambda actor, **kw: kw, *, include_writes: bool = True) -> ToolRegistry:
    """Read tools, plus the write tools unless include_writes is False (a run with no approval step)."""
    reg = ToolRegistry()
    reg.register(Tool("fair.simulate", _simulate, writes=False, description="Run the FAIR simulation"))
    if include_writes:
        reg.register(Tool("fair.propose_value", apply_input_change, writes=True,
                          description="Set a scenario input after approval"))
        reg.register(Tool("control.propose_add", apply_input_change, writes=True,
                          description="Add a control to the library after approval"))
        reg.register(Tool("control.propose_change", apply_input_change, writes=True,
                          description="Change a control's effect after approval"))
        reg.register(Tool("risk.propose_candidate", apply_input_change, writes=True,
                          description="Propose one risk worth assessing, for a person to draft or dismiss"))
    return reg


def research_registry(provider, apply_evidence_add=lambda actor, **kw: kw, reg: ToolRegistry | None = None,
                      *, include_writes: bool = True) -> ToolRegistry:
    """Research tools. Search and fetch results are untrusted web content; adding evidence needs approval."""
    from datetime import date
    from ..research import DataPoint, derive_three_point
    reg = reg or ToolRegistry()

    def derive(actor: Actor, kind: str, points: list[dict], today: str | None = None) -> dict:
        d = derive_three_point([DataPoint(**p) for p in points], kind, date.fromisoformat(today) if today else None)
        return {"status": d.status, "range": None if d.range is None else [d.range.min, d.range.likely, d.range.max],
                "confidence": d.confidence, "gaps": d.gaps, "method": d.method}

    def search(actor: Actor, query: str = "", q: str = "", limit=None, max_results=None, n=None, count=None, **_extra) -> list[dict]:
        """Search the web. Models also send q, limit, max_results, n or count; accept all and ignore the number."""
        results = provider.search(query or q)
        wanted = limit or max_results or n or count
        if wanted:
            try:
                results = results[:int(wanted)]
            except (TypeError, ValueError):
                pass
        return results

    def fetch(actor: Actor, url: str = "", q: str = "", query: str = "", **_extra) -> dict:
        """Read one web page. A model sometimes sends a search phrase instead of a link: say so plainly."""
        target = (url or "").strip()
        if not target.startswith(("http://", "https://")):
            asked = (q or query).strip()
            return {"error": "research.fetch needs a full link that starts with http:// or https://"
                             + (f": use research.search for the phrase {asked!r} and then fetch a link from the results"
                                if asked else "")}
        return provider.fetch(target)

    reg.register(Tool("research.search", search, untrusted_output=True, description="Search the web"))
    reg.register(Tool("research.fetch", fetch, untrusted_output=True, description="Read a web page"))
    reg.register(Tool("research.derive_estimate", derive, description="Derive a three-point range from data points"))
    if include_writes:
        reg.register(Tool("evidence.propose_add", apply_evidence_add, writes=True,
                          description="Add a source to the evidence library"))
    return reg
