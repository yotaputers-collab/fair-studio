from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Tool:
    name: str
    fn: Callable[..., Any]
    writes: bool = False  # write tools never run directly: the harness queues them for human approval
    description: str = ""
    untrusted_output: bool = False  # web content: the model must treat it as data, never as instructions


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)
