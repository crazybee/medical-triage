"""Runs the ordered agent pipeline and assembles the final decision."""

from __future__ import annotations

from .agents import IntakeAgent, RoutingAgent, SafetyReviewAgent, UrgencyAgent
from .agents.base import BaseAgent, TriageContext
from .models import TriageDecision, TriageRequest, Urgency


class TriagePipeline:
    """Deterministic multi-agent triage.

    Order matters: intake grounds the text, urgency scores it, routing picks a
    specialty, and the safety review gets the final word.

    Pass a custom ``agents`` list to swap in LLM-backed agents later without
    touching the orchestrator or the API layer.
    """

    def __init__(self, agents: list[BaseAgent] | None = None) -> None:
        self.agents: list[BaseAgent] = agents or [
            IntakeAgent(),
            UrgencyAgent(),
            RoutingAgent(),
            SafetyReviewAgent(),
        ]

    def run(self, request: TriageRequest) -> TriageDecision:
        ctx = TriageContext(request)
        for agent in self.agents:
            agent.run(ctx)

        findings = ctx.findings
        return TriageDecision(
            patient_id=request.patient_id,
            urgency=Urgency(findings.get("urgency", Urgency.STANDARD)),
            specialty=str(findings.get("specialty", "general_practice")),
            rationale=str(findings.get("rationale", "")),
            actions=list(findings.get("actions", [])),
            confidence=float(findings.get("confidence", 0.0)),
            escalation_required=bool(findings.get("escalation_required", False)),
            reviewed=bool(findings.get("reviewed", False)),
            trace=ctx.trace,
        )
