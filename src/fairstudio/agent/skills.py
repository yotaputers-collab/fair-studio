"""Skills are folders with a SKILL.md: a short manifest plus instructions for the model.

    ---
    name: fair-quantification
    description: when to use this skill
    tools: fair.simulate, fair.propose_value
    ---
    (instructions for the model)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SkillManifest:
    name: str
    description: str
    tools: tuple[str, ...]
    instructions: str


def parse_skill_md(text: str) -> SkillManifest:
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with a --- header")
    _, head, body = text.split("---", 2)
    meta = {}
    for line in head.strip().splitlines():
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    for k in ("name", "description"):
        if not meta.get(k):
            raise ValueError(f"SKILL.md is missing '{k}'")
    tools = tuple(t.strip() for t in meta.get("tools", "").split(",") if t.strip())
    return SkillManifest(meta["name"], meta["description"], tools, body.strip())


def load_skills(root: str | Path) -> dict[str, SkillManifest]:
    out = {}
    for f in sorted(Path(root).glob("*/SKILL.md")):
        m = parse_skill_md(f.read_text())
        out[m.name] = m
    return out
