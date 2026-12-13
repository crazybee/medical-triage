"""Apply the deterministic safety rules after a model draft.

The model may propose a disposition. Red-flag rules and ``SafetyReviewAgent``
have the last word, and a missing model draft is held for a human.
"""

from __future__ import annotations

from typing import Any

from .. import policy
from ..agents import IntakeAgent, RoutingAgent, SafetyReviewAgent, UrgencyAgent
from ..agents.base import TriageContext
from ..config import Settings
from ..models import AgentTrace, TriageDecision, TriageRequest, Urgency


def _coerce_urgency(value: Any, fallback: Urgency) -> tuple[Urgency, bool]:
    try:
        return Urgency(str(value)), True
    except ValueError:
        return fallback, False


def _coerce_confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number < 0.0 or number > 1.0:
        return 0.0
    return number


def _coerce_actions(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _rule_context(request: TriageRequest) -> TriageContext:
    ctx = TriageContext(request)
    for agent in (IntakeAgent(), UrgencyAgent(), RoutingAgent()):
        agent.run(ctx)
    return ctx


def _stamp(traces: list[AgentTrace], correlation_id: str) -> list[AgentTrace]:
    for step in traces:
        step.data.setdefault("correlation_id", correlation_id)
    return traces


def apply_rule_overlay(
    request: TriageRequest,
    model_findings: dict[str, Any] | None,
    *,
    settings: Settings,
    correlation_id: str,
    tool_failures: list[str] | None = None,
    blocked_reason: str | None = None,
    agent_messages: list[tuple[str, str]] | None = None,
    tracing_note: str | None = None,
) -> TriageDecision:
    """Merge a model draft with the rule pipeline and return a decision."""
    failures = [item for item in (tool_failures or []) if item]
    rules = _rule_context(request)
    rule_urgency = Urgency(rules.get("urgency", Urgency.STANDARD))
    rule_specialty = str(rules.get("specialty", policy.DEFAULT_SPECIALTY))
    model_unusable = model_findings is None

    if model_unusable:
        urgency = rule_urgency
        specialty = rule_specialty
        confidence = 0.0
        actions = list(rules.get("actions", []))
        rationale = str(rules.get("rationale", ""))
        if blocked_reason:
            rationale = f"input blocked before the model ran: {blocked_reason} | {rationale}"
        else:
            rationale = f"model output was not usable; held for human review | {rationale}"
    else:
        urgency, urgency_ok = _coerce_urgency(model_findings.get("urgency"), rule_urgency)
        specialty = str(model_findings.get("specialty") or rule_specialty).strip() or rule_specialty
        confidence = _coerce_confidence(model_findings.get("confidence"))
        actions = _coerce_actions(model_findings.get("actions"))
        rationale = str(model_findings.get("rationale") or "")
        if not urgency_ok:
            confidence = 0.0
            rationale = f"model urgency was not a known level | {rationale}".strip(" |")
        if rule_urgency is Urgency.EMERGENCY and urgency is not Urgency.EMERGENCY:
            urgency = Urgency.EMERGENCY
            specialty = rule_specialty
            actions = policy.actions_for(Urgency.EMERGENCY, specialty)
            rationale = f"{rationale} | rule overlay: red-flag symptoms stay emergency".strip(" |")
        elif not actions:
            actions = policy.actions_for(urgency, specialty)

    if failures:
        rationale = f"{rationale} | tool failure: {'; '.join(failures)}".strip(" |")
    if tracing_note:
        rationale = f"{rationale} | {tracing_note}".strip(" |")

    draft = TriageContext(request)
    draft.findings.update(
        {
            "urgency": urgency,
            "specialty": specialty,
            "rationale": rationale,
            "actions": actions,
            "confidence": confidence,
            "high_risk_history": policy.high_risk_history(list(request.history)),
            "pregnancy_status_unknown": policy.pregnancy_status_unconfirmed(
                request.age,
                request.gender.value if request.gender is not None else None,
                list(request.history),
            ),
            "escalation_required": bool(failures) or model_unusable or bool(blocked_reason),
        }
    )
    SafetyReviewAgent(settings).run(draft)

    traces: list[AgentTrace] = []
    if blocked_reason:
        traces.append(
            AgentTrace(
                agent="content_safety",
                duration_ms=0,
                notes=blocked_reason,
            )
        )
    if agent_messages:
        for name, text in agent_messages:
            traces.append(
                AgentTrace(
                    agent=name or "agent",
                    duration_ms=0,
                    notes=text[:500],
                )
            )
    else:
        traces.extend(rules.trace)
    traces.extend(draft.trace)

    return TriageDecision(
        patient_id=request.patient_id,
        urgency=Urgency(draft.get("urgency", urgency)),
        specialty=str(draft.get("specialty", specialty)),
        rationale=str(draft.get("rationale", rationale)),
        actions=list(draft.get("actions", actions)),
        confidence=float(draft.get("confidence", confidence)),
        escalation_required=bool(draft.get("escalation_required", True)),
        reviewed=bool(draft.get("reviewed", False)),
        trace=_stamp(traces, correlation_id),
        correlation_id=correlation_id,
    )
