"""Agent 1: normalise the free text and extract known clinical phrases."""

from __future__ import annotations

from typing import Any

from .. import policy
from ..models import TriageRequest
from .base import BaseAgent, TriageContext


class IntakeAgent(BaseAgent):
    """Cleans up the request and grounds later agents in matched phrases.

    Nothing clinical is decided here: the agent only lowers the text to a
    canonical form and records which known phrases appear in it.
    """

    name = "intake"

    def handle(self, ctx: TriageContext) -> dict[str, Any]:
        request: TriageRequest = ctx.request
        text = " ".join(request.symptoms.lower().split())

        matched = sorted(
            (term for term in policy.all_terms() if term in text),
            key=len,
            reverse=True,
        )

        gender = request.gender.value if request.gender is not None else None
        confirm_pregnancy = policy.pregnancy_status_unconfirmed(
            request.age, gender, request.history
        )
        notes = f"matched {len(matched)} clinical term(s)"
        if confirm_pregnancy:
            notes += "; pregnancy status not recorded"

        findings: dict[str, Any] = {
            "normalized_symptoms": text,
            "matched_terms": matched,
            "high_risk_history": policy.high_risk_history(request.history),
            "age": request.age,
            "gender": gender,
            "pregnancy_status_unknown": confirm_pregnancy,
            "_notes": notes,
        }
        return findings
