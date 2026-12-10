"""The agent harness: runs a model with skills and tools under platform rules.

Rules enforced here (not left to the model):
  1. A tool runs only if a skill ENABLED for the actor's organisation lists it.
  2. Write tools never run directly. They become a pending change that a person must approve.
  3. Every suggestion must carry a basis (source type and reference), or it is rejected.
  4. Roles limit what can be done (viewers and reviewers cannot make or approve AI changes).
  5. Every step is written to an append-only audit log.
  6. Web sources must carry a link and the date read; fetched web content is marked untrusted.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .llm import Action, LLMClient, Say, Suggestion, ToolCall
from .skills import SkillManifest
from .tools import ToolRegistry

SOURCE_TYPES = {"your_data", "public", "regulator", "standard", "expert"}
WEB_SOURCE_TYPES = {"public", "regulator", "standard"}
CAN_USE_WRITE_TOOLS = {"admin", "analyst"}
CAN_APPROVE_AI_CHANGES = {"admin", "analyst"}


@dataclass(frozen=True)
class Actor:
    user_id: str
    org_id: str
    role: str  # admin | analyst | reviewer | viewer


@dataclass
class ProposedChange:
    id: int
    org_id: str
    tool: str
    args: dict
    proposed_by: str
    status: str = "pending"  # pending | approved | rejected
    result: Any = None


@dataclass
class RunResult:
    messages: list[str] = field(default_factory=list)
    suggestions: list[Suggestion] = field(default_factory=list)
    rejected: list[tuple[Suggestion, str]] = field(default_factory=list)
    pending: list[ProposedChange] = field(default_factory=list)
    denied: list[tuple[str, str]] = field(default_factory=list)


class Harness:
    def __init__(self, skills: dict[str, SkillManifest], tools: ToolRegistry, llm: LLMClient,
                 org_skills: dict[str, set[str]], max_steps: int = 8) -> None:
        self.skills, self.tools, self.llm = skills, tools, llm
        self.org_skills = org_skills  # org_id -> enabled skill names (set by org admins)
        self.max_steps = max_steps
        self.audit: list[dict] = []
        self.changes: dict[int, ProposedChange] = {}
        self._ids = itertools.count(1)

    # -- audit -------------------------------------------------------------
    def _log(self, actor: Actor, type_: str, **detail: Any) -> None:
        self.audit.append({"ts": datetime.now(timezone.utc).isoformat(), "org_id": actor.org_id,
                           "user_id": actor.user_id, "type": type_, **detail})

    def _allowed_tools(self, org_id: str) -> set[str]:
        names = self.org_skills.get(org_id, set())
        return {t for n in names if n in self.skills for t in self.skills[n].tools}

    @staticmethod
    def _check_basis(s: Suggestion) -> str | None:
        if not s.basis:
            return "a suggestion must show its basis"
        for b in s.basis:
            if b.source_type not in SOURCE_TYPES or not b.reference.strip():
                return "each basis item needs a valid source type and a reference"
            if b.source_type in WEB_SOURCE_TYPES and not (b.url.startswith("http") and b.retrieved_at.strip()):
                return "public, regulator and standard sources need a link and the date they were read"
        if s.confidence not in {"high", "medium", "low"}:
            return "confidence must be high, medium or low"
        return None

    # -- run ---------------------------------------------------------------
    def run(self, actor: Actor, message: str) -> RunResult:
        res = RunResult()
        history: list[dict] = [{"role": "user", "content": message}]
        self._log(actor, "run_started", message=message)
        allowed = self._allowed_tools(actor.org_id)
        enabled = [{"name": n, "description": self.skills[n].description, "instructions": self.skills[n].instructions}
                   for n in sorted(self.org_skills.get(actor.org_id, set())) if n in self.skills]
        for _ in range(self.max_steps):
            actions: list[Action] = self.llm.step(history, enabled)
            finished = False
            for a in actions:
                if isinstance(a, Say):
                    res.messages.append(a.text); finished = True
                elif isinstance(a, Suggestion):
                    err = self._check_basis(a)
                    if err:
                        res.rejected.append((a, err)); self._log(actor, "suggestion_rejected", target=a.target, reason=err)
                        history.append({"role": "system", "content": f"suggestion rejected: {err}"})
                    else:
                        res.suggestions.append(a); self._log(actor, "suggestion", target=a.target, confidence=a.confidence,
                                                             basis=[b.reference for b in a.basis])
                elif isinstance(a, ToolCall):
                    self._handle_tool(actor, a, allowed, res, history)
            if finished:
                break
        self._log(actor, "run_finished")
        return res

    def _handle_tool(self, actor: Actor, call: ToolCall, allowed: set[str], res: RunResult, history: list[dict]) -> None:
        tool = self.tools.get(call.tool)
        if tool is None or call.tool not in allowed:
            reason = "tool is not enabled for this organisation"
        elif tool.writes and actor.role not in CAN_USE_WRITE_TOOLS:
            reason = f"role '{actor.role}' cannot make changes"
        else:
            reason = ""
        if reason:
            res.denied.append((call.tool, reason)); self._log(actor, "tool_denied", tool=call.tool, reason=reason)
            history.append({"role": "system", "content": f"tool denied: {reason}"})
            return
        if tool.writes:
            ch = ProposedChange(next(self._ids), actor.org_id, call.tool, call.args, actor.user_id)
            self.changes[ch.id] = ch; res.pending.append(ch)
            self._log(actor, "change_proposed", change_id=ch.id, tool=call.tool)
            history.append({"role": "tool", "content": f"change {ch.id} is waiting for approval"})
        else:
            # A model can send wrong argument names. That must not crash the whole run: report it and go on.
            try:
                out = tool.fn(actor, **call.args)
            except TypeError as e:
                reason = f"wrong arguments for {call.tool}: {e}"
                res.denied.append((call.tool, reason)); self._log(actor, "tool_failed", tool=call.tool, reason=reason)
                history.append({"role": "system", "content": f"tool failed: {reason}. Use the argument names in the skill."})
                return
            self._log(actor, "tool_run", tool=call.tool)
            history.append({"role": "tool", "content": out, "untrusted": tool.untrusted_output})

    # -- approvals ----------------------------------------------------------
    def decide(self, actor: Actor, change_id: int, approve: bool) -> ProposedChange:
        ch = self.changes.get(change_id)
        if ch is None or ch.org_id != actor.org_id:  # other organisations' changes are invisible
            raise PermissionError("no such change")
        if actor.role not in CAN_APPROVE_AI_CHANGES:
            self._log(actor, "approval_denied", change_id=change_id)
            raise PermissionError(f"role '{actor.role}' cannot approve AI changes")
        if ch.status != "pending":
            raise ValueError(f"change already {ch.status}")
        if approve:
            ch.result = self.tools.get(ch.tool).fn(actor, **ch.args)
            ch.status = "approved"
        else:
            ch.status = "rejected"
        self._log(actor, "change_" + ch.status, change_id=change_id, tool=ch.tool)
        return ch
