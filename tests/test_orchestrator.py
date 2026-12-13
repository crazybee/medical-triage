"""Pipeline behaviour: urgency, routing, escalation, audit trail."""

from __future__ import annotations

import pytest

from triage import TriagePipeline, TriageRequest, Urgency


@pytest.fixture()
def pipeline() -> TriagePipeline:
    return TriagePipeline()


def run(pipeline: TriagePipeline, **kwargs):
    return pipeline.run(TriageRequest(patient_id="p-1", **kwargs))


def test_red_flag_symptom_is_emergency(pipeline: TriagePipeline) -> None:
    decision = run(pipeline, symptoms="Crushing chest pain and shortness of breath")

    assert decision.urgency is Urgency.EMERGENCY
    assert decision.specialty in {"cardiology", "pulmonology"}
    assert decision.escalation_required is True
    assert decision.confidence >= 0.9


def test_routine_symptom_is_standard(pipeline: TriagePipeline) -> None:
    decision = run(pipeline, symptoms="Sore throat and runny nose for three days", age=30)

    assert decision.urgency is Urgency.STANDARD
    assert decision.specialty == "otolaryngology"
    assert decision.escalation_required is False


def test_unrecognised_text_escalates_to_human(pipeline: TriagePipeline) -> None:
    decision = run(pipeline, symptoms="I just feel a bit off today")

    assert decision.urgency is Urgency.SELF_CARE
    assert decision.confidence < 0.6
    assert decision.escalation_required is True
    assert any("triage nurse" in action for action in decision.actions)


def test_vulnerable_age_raises_urgency(pipeline: TriagePipeline) -> None:
    decision = run(pipeline, symptoms="Mild cough", age=82)

    assert decision.urgency is Urgency.URGENT
    assert "vulnerable age band" in decision.rationale


def test_female_reproductive_age_asks_for_pregnancy_status(pipeline: TriagePipeline) -> None:
    decision = run(
        pipeline,
        symptoms="Sore throat and runny nose for three days",
        age=30,
        gender="female",
    )

    assert decision.urgency is Urgency.STANDARD
    assert decision.escalation_required is True
    assert "pregnancy status not recorded" in decision.rationale
    intake = decision.trace[0]
    assert intake.data["gender"] == "female"
    assert intake.data["pregnancy_status_unknown"] is True


def test_recorded_pregnancy_is_not_asked_again(pipeline: TriagePipeline) -> None:
    decision = run(
        pipeline,
        symptoms="Sore throat and runny nose for three days",
        age=30,
        gender="female",
        history=["pregnant"],
    )

    assert decision.trace[0].data["pregnancy_status_unknown"] is False
    assert "pregnancy status not recorded" not in decision.rationale


def test_male_patient_skips_the_pregnancy_check(pipeline: TriagePipeline) -> None:
    decision = run(
        pipeline,
        symptoms="Sore throat and runny nose for three days",
        age=30,
        gender="male",
    )

    assert decision.escalation_required is False
    assert decision.trace[0].data["pregnancy_status_unknown"] is False


def test_high_risk_history_forces_review(pipeline: TriagePipeline) -> None:
    decision = run(
        pipeline,
        symptoms="Slight headache",
        age=40,
        history=["takes an anticoagulant daily"],
    )

    assert decision.escalation_required is True
    assert "high-risk history" in decision.rationale


def test_every_agent_is_traced(pipeline: TriagePipeline) -> None:
    decision = run(pipeline, symptoms="Persistent vomiting and dizziness")

    assert [step.agent for step in decision.trace] == [
        "intake",
        "urgency",
        "routing",
        "safety_review",
    ]
    assert all(step.duration_ms >= 0 for step in decision.trace)


def test_custom_agent_list_is_respected() -> None:
    from triage.agents import IntakeAgent

    decision = TriagePipeline(agents=[IntakeAgent()]).run(
        TriageRequest(patient_id="p-2", symptoms="chest pain")
    )

    assert [step.agent for step in decision.trace] == ["intake"]
    assert decision.urgency is Urgency.STANDARD  # default when nothing scored it
