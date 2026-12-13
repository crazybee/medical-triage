"""Agent 2: score urgency from the extracted phrases and patient age."""

from __future__ import annotations

from typing import Any

from .. import policy
from ..models import Urgency
from .base import BaseAgent, TriageContext


class UrgencyAgent(BaseAgent):
    """Assigns one of four urgency levels plus a confidence score.

    Confidence is intentionally lower when nothing known is matched, so the
    safety review can hand the case to a human instead of guessing.
    """

    name = "urgency"

    def handle(self, ctx: TriageContext) -> dict[str, Any]:
        matched: list[str] = list(ctx.get("matched_terms", []))
        age = ctx.request.age

        emergency_hits = [t for t in matched if t in policy.EMERGENCY_TERMS]
        urgent_hits = [t for t in matched if t in policy.URGENT_TERMS]
        routine_hits = [t for t in matched if t in policy.ROUTINE_TERMS]

        if emergency_hits:
            urgency = Urgency.EMERGENCY
            confidence = 0.93
            reason = "red-flag symptom(s): " + ", ".join(emergency_hits)
        elif urgent_hits:
            urgency = Urgency.URGENT
            confidence = 0.82
            reason = "urgent symptom(s): " + ", ".join(urgent_hits)
        elif routine_hits:
            urgency = Urgency.STANDARD
            confidence = 0.72
            reason = "routine symptom(s): " + ", ".join(routine_hits)
        elif matched:
            urgency = Urgency.SELF_CARE
            confidence = 0.70
            reason = "no time-sensitive symptom(s) detected"
        else:
            urgency = Urgency.SELF_CARE
            confidence = 0.55
            reason = "no recognised clinical term in the description"

        if policy.is_vulnerable_age(age) and urgency in (Urgency.STANDARD, Urgency.SELF_CARE):
            urgency = Urgency.URGENT
            confidence = round(max(confidence, 0.75), 2)
            reason += f"; vulnerable age band (age {age}) raises urgency"

        return {
            "urgency": urgency,
            "confidence": round(confidence, 2),
            "rationale": reason,
            "_notes": f"{urgency.value} @ {confidence:.2f}",
        }
