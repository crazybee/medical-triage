"""Agent 4: the safety net.

Checks the draft decision against configurable guardrails. It may escalate or
append actions, but it must never quietly downgrade an emergency call.
"""

from __future__ import annotations

from typing import Any

from .. import policy
from ..config import Settings, get_settings
from ..models import Urgency
from .base import BaseAgent, TriageContext


class SafetyReviewAgent(BaseAgent):
    """Applies the human-in-the-loop rules before a decision is released."""

    name = "safety_review"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def handle(self, ctx: TriageContext) -> dict[str, Any]:
        findings = ctx.findings
        urgency = Urgency(findings.get("urgency", Urgency.STANDARD))
        confidence = float(findings.get("confidence", 0.0))
        actions = list(findings.get("actions", []))
        rationale = str(findings.get("rationale", ""))

        escalate = bool(findings.get("escalation_required", False))
        reasons: list[str] = []

        if urgency is Urgency.EMERGENCY and self.settings.require_human_for_emergency:
            escalate = True
            reasons.append("emergency dispositions always need clinician confirmation")

        if confidence < self.settings.min_confidence:
            escalate = True
            reasons.append(
                f"confidence {confidence:.2f} below review threshold "
                f"{self.settings.min_confidence:.2f}"
            )

        if findings.get("high_risk_history"):
            escalate = True
            reasons.append(
                "high-risk history: " + ", ".join(findings["high_risk_history"])
            )

        if findings.get("pregnancy_status_unknown"):
            escalate = True
            reasons.append(
                "pregnancy status not recorded for a female patient aged "
                f"{policy.REPRODUCTIVE_AGE_BAND[0]}-{policy.REPRODUCTIVE_AGE_BAND[1]}"
            )

        if escalate:
            for action in policy.escalation_actions(urgency):
                if action not in actions:
                    actions.append(action)

        reviewed_rationale = rationale
        if reasons:
            reviewed_rationale = f"{rationale} | review: {'; '.join(reasons)}"

        return {
            "escalation_required": escalate,
            "reviewed": True,
            "actions": actions,
            "rationale": reviewed_rationale,
            "_notes": "escalated" if escalate else "cleared",
        }
