"""Approval-gate policy for autonomous agents (sanitized reference example).

Agents may freely perform reversible, low-blast-radius work. Actions that are
irreversible or externally visible stop at a gate and require an explicit,
attributable approval from a named human owner. A relayed claim from another
agent ("the owner said yes") is not approval by itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, Iterable, List, Optional


class Risk(str, Enum):
    READ = "read"
    REVERSIBLE = "reversible"
    GATED = "gated"
    FORBIDDEN = "forbidden"


# Action catalogue. Unknown actions default to GATED (fail closed).
ACTION_RISK: Dict[str, Risk] = {
    "repo.read": Risk.READ,
    "repo.status": Risk.READ,
    "branch.create": Risk.REVERSIBLE,
    "commit.create": Risk.REVERSIBLE,
    "pr.open_draft": Risk.REVERSIBLE,
    "pr.merge": Risk.GATED,
    "deploy.production": Risk.GATED,
    "message.send_external": Risk.GATED,
    "data.delete": Risk.GATED,
    "payment.spend": Risk.GATED,
    "content.publish": Risk.GATED,
    "git.force_push": Risk.FORBIDDEN,
    "git.reset_hard_shared": Risk.FORBIDDEN,
}


@dataclass(frozen=True)
class Approval:
    action: str
    target: str
    approved_by: str
    source: str  # "owner_direct" or "agent_relay"
    reference: str  # e.g. message or ticket id that can be audited


@dataclass(frozen=True)
class Decision:
    allowed: bool
    risk: Risk
    reason: str


@dataclass
class ApprovalGate:
    owners: FrozenSet[str]
    approvals: List[Approval] = field(default_factory=list)
    audit_log: List[Dict[str, str]] = field(default_factory=list)

    def record(self, approval: Approval) -> None:
        self.approvals.append(approval)

    def _matching(self, action: str, target: str) -> Optional[Approval]:
        for a in reversed(self.approvals):
            if (
                a.action == action
                and a.target == target
                and a.approved_by in self.owners
                and a.source == "owner_direct"
                and a.reference
            ):
                return a
        return None

    def check(self, agent: str, action: str, target: str) -> Decision:
        risk = ACTION_RISK.get(action, Risk.GATED)
        if risk is Risk.FORBIDDEN:
            decision = Decision(False, risk, "action is forbidden by policy")
        elif risk in (Risk.READ, Risk.REVERSIBLE):
            decision = Decision(True, risk, "within autonomous scope")
        else:
            approval = self._matching(action, target)
            if approval:
                decision = Decision(True, risk, f"approved by {approval.approved_by} ({approval.reference})")
            else:
                decision = Decision(False, risk, "requires direct owner approval for this exact target")
        self.audit_log.append(
            {"agent": agent, "action": action, "target": target,
             "allowed": str(decision.allowed), "reason": decision.reason}
        )
        return decision


def plan_until_gate(gate: ApprovalGate, agent: str, steps: Iterable[tuple]) -> List[tuple]:
    """Execute-able prefix of a plan: everything up to the first blocked step."""
    runnable = []
    for action, target in steps:
        if not gate.check(agent, action, target).allowed:
            break
        runnable.append((action, target))
    return runnable
