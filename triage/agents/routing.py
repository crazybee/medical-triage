"""Agent 3: pick the specialty that should see the patient next."""

from __future__ import annotations

from typing import Any

from .. import policy
from ..models import Urgency
from .base import BaseAgent, TriageContext


class RoutingAgent(BaseAgent):
    """Scores specialties by phrase overlap and drafts the patient actions."""

    name = "routing"

    def handle(self, ctx: TriageContext) -> dict[str, Any]:
        matched = set(ctx.get("matched_terms", []))

        scores = {name: len(phrases & matched) for name, phrases in policy.SPECIALTY_RULES.items()}
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))

        if ranked and ranked[0][1] > 0:
            specialty = ranked[0][0]
            alternatives = [name for name, score in ranked[1:4] if score > 0]
        else:
            specialty = policy.DEFAULT_SPECIALTY
            alternatives = []

        urgency = Urgency(ctx.get("urgency", Urgency.STANDARD))
        actions = policy.actions_for(urgency, specialty)

        return {
            "specialty": specialty,
            "alternate_specialties": alternatives,
            "actions": actions,
            "_notes": f"routed to {specialty}",
        }
