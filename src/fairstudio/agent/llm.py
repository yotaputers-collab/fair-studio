"""Model access is behind one small interface so the platform admin can choose and swap models per task.
No provider is wired in yet; ScriptedLLM is for tests and offline demos."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class BasisItem:
    source_type: str   # your_data | public | regulator | standard | expert
    reference: str
    note: str = ""
    url: str = ""           # required for public, regulator and standard sources
    retrieved_at: str = ""  # ISO date the page was read


@dataclass
class Suggestion:
    kind: str          # e.g. "input_range", "control_effect", "scenario"
    target: str        # e.g. "SCN-01.vuln"
    value: Any
    confidence: str    # high | medium | low
    basis: list[BasisItem] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)


@dataclass
class ToolCall:
    tool: str
    args: dict


@dataclass
class Say:
    text: str


Action = ToolCall | Suggestion | Say


class LLMClient(Protocol):
    def step(self, history: list[dict], skills: list[dict]) -> list[Action]: ...


class ScriptedLLM:
    """Returns pre-set action lists, one per step."""
    def __init__(self, script: list[list[Action]]) -> None:
        self._script = list(script)

    def step(self, history: list[dict], skills: list[dict]) -> list[Action]:
        self.last_history = history
        return self._script.pop(0) if self._script else [Say("done")]
