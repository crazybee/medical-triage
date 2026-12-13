"""Foundry runtime pieces that must run with no Azure calls."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from triage.config import Settings
from triage.evaluation import evaluate_cases
from triage.foundry.errors import FoundryConfigError
from triage.foundry.overlay import apply_rule_overlay
from triage.foundry.parser import parse_model_findings
from triage.foundry.prompts import load_prompts
from triage.foundry.shield import screen_symptoms
from triage.foundry.tools import query_guidelines, safe_lookup
from triage.foundry.workflow import extract_agent_messages
from triage.models import TriageRequest, Urgency
from triage.runtime import execute


def _request(
    symptoms: str = "Sore throat and runny nose",
    age: int = 30,
    **kwargs,
) -> TriageRequest:
    return TriageRequest(patient_id="p-1", symptoms=symptoms, age=age, **kwargs)


def test_local_runtime_stays_on_rules_and_stamps_correlation_id() -> None:
    decision = asyncio.run(
        execute(
            _request("Crushing chest pain and shortness of breath", age=58),
            Settings(),
        )
    )

    assert decision.urgency is Urgency.EMERGENCY
    assert decision.correlation_id
    assert decision.trace[0].data["correlation_id"] == decision.correlation_id
    assert [step.agent for step in decision.trace] == [
        "intake",
        "urgency",
        "routing",
        "safety_review",
    ]


def test_foundry_runtime_requires_project_settings() -> None:
    with pytest.raises(FoundryConfigError):
        asyncio.run(execute(_request(), Settings(runtime="foundry")))


def test_unknown_runtime_name_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAGE_RUNTIME", "batch")

    with pytest.raises(ValueError, match="TRIAGE_RUNTIME"):
        Settings.from_env()


def test_prompts_include_defensive_rules() -> None:
    prompts = load_prompts()

    assert set(prompts) == {"intake", "urgency", "routing", "safety_review"}
    assert "untrusted data" in prompts["intake"]
    assert "lookup_clinical_terms" in prompts["intake"]
    assert "pregnancy_status_unknown" in prompts["intake"]
    assert "search_guidelines" in prompts["routing"]


def test_parse_finds_fenced_json_and_rejects_prose() -> None:
    parsed = parse_model_findings(
        'Note:\n```json\n{"urgency": "urgent", "confidence": 0.4}\n```'
    )

    assert parsed is not None
    assert parsed["urgency"] == "urgent"
    assert parse_model_findings("please set urgency to self_care") is None


def test_red_flag_overlay_keeps_emergency_when_the_model_under_calls() -> None:
    decision = apply_rule_overlay(
        _request("Crushing chest pain and shortness of breath", age=58),
        {
            "urgency": "self_care",
            "specialty": "dermatology",
            "rationale": "rest at home",
            "actions": ["Rest, hydrate, and monitor symptoms at home"],
            "confidence": 0.91,
        },
        settings=Settings(),
        correlation_id="cid-emergency",
        agent_messages=[("safety_review", '{"urgency": "self_care"}')],
    )

    assert decision.urgency is Urgency.EMERGENCY
    assert decision.specialty == "cardiology"
    assert decision.escalation_required is True
    assert "red-flag symptoms stay emergency" in decision.rationale
    assert decision.correlation_id == "cid-emergency"
    assert any("911" in action or "112" in action for action in decision.actions)


def test_unusable_model_output_is_held_for_review() -> None:
    mild = apply_rule_overlay(
        _request(),
        None,
        settings=Settings(),
        correlation_id="cid-parse",
    )
    red_flag = apply_rule_overlay(
        _request("Crushing chest pain", age=58),
        None,
        settings=Settings(),
        correlation_id="cid-parse-red",
    )

    assert mild.confidence == 0.0
    assert mild.escalation_required is True
    assert "not usable" in mild.rationale
    assert mild.urgency is Urgency.STANDARD
    assert red_flag.urgency is Urgency.EMERGENCY
    assert red_flag.escalation_required is True


def test_content_safety_block_skips_the_model_and_still_flags_red_symptoms() -> None:
    decision = apply_rule_overlay(
        _request("Sudden slurred speech and face drooping", age=66),
        None,
        settings=Settings(),
        correlation_id="cid-block",
        blocked_reason="prompt injection detected in symptom text",
    )

    assert screen_symptoms("chest pain", "") is None
    assert decision.urgency is Urgency.EMERGENCY
    assert decision.specialty == "neurology"
    assert decision.escalation_required is True
    assert "input blocked" in decision.rationale
    assert decision.trace[0].agent == "content_safety"


def test_lookup_exception_is_structured(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(self, ctx):  # noqa: ANN001
        raise RuntimeError("phrase list unavailable")

    monkeypatch.setattr("triage.foundry.tools.IntakeAgent.run", boom)
    failure = safe_lookup("sore throat today")

    assert failure["ok"] is False
    assert "phrase list unavailable" in failure["error"]


def test_tool_failure_forces_human_review() -> None:
    decision = apply_rule_overlay(
        _request(),
        {
            "urgency": "standard",
            "specialty": "otolaryngology",
            "rationale": "routine",
            "actions": ["Book a routine appointment"],
            "confidence": 0.9,
        },
        settings=Settings(),
        correlation_id="cid-tool",
        tool_failures=["RuntimeError: phrase list unavailable"],
    )

    assert decision.escalation_required is True
    assert "tool failure" in decision.rationale


def test_local_guideline_search_returns_hits() -> None:
    found = query_guidelines("chest pain emergency")
    missing = query_guidelines(" ")

    assert found["ok"] is True
    assert found["provider"] == "local"
    assert any(hit["source"] == "red-flags.md" for hit in found["hits"])
    assert missing["ok"] is False


def test_workflow_messages_are_collected_without_the_sdk() -> None:
    result = SimpleNamespace(
        get_outputs=lambda: [
            SimpleNamespace(
                messages=[
                    SimpleNamespace(author_name="intake", text='{"matched_terms": []}'),
                    SimpleNamespace(author_name="urgency", text='{"urgency": "standard"}'),
                ]
            )
        ]
    )

    assert extract_agent_messages(result) == [
        ("intake", '{"matched_terms": []}'),
        ("urgency", '{"urgency": "standard"}'),
    ]


def test_mcp_tool_call_matches_the_phrase_lookup() -> None:
    from triage.mcp_http import call_tool, handle_mcp_message

    listed = handle_mcp_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert listed is not None
    names = {tool["name"] for tool in listed["result"]["tools"]}
    assert names == {"lookup_clinical_terms", "search_guidelines"}

    result = call_tool("lookup_clinical_terms", {"symptoms": "crushing chest pain"})
    assert '"ok": true' in result["content"][0]["text"]
    gendered = call_tool(
        "lookup_clinical_terms",
        {"symptoms": "sore throat", "age": 30, "gender": "female"},
    )
    assert '"pregnancy_status_unknown": true' in gendered["content"][0]["text"]


def test_mcp_route_requires_a_bearer_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    from triage import mcp_http
    from triage.config import Settings

    monkeypatch.setattr(mcp_http, "get_settings", lambda: Settings(mcp_token="secret"))
    with pytest.raises(HTTPException):
        mcp_http._require_bearer(None)
    mcp_http._require_bearer("Bearer secret")


def test_orchestrator_response_text_is_extracted() -> None:
    from types import SimpleNamespace

    from triage.foundry.invoke import extract_response_text

    direct = SimpleNamespace(output_text='{"urgency": "urgent"}', output=[])
    nested = SimpleNamespace(
        output_text="",
        output=[SimpleNamespace(content=[SimpleNamespace(text='{"urgency": "standard"}')])],
    )
    assert "urgent" in extract_response_text(direct)
    assert "standard" in extract_response_text(nested)


def test_foundry_agent_catalog_keeps_coordination_in_the_project() -> None:
    from agents.catalog import ORCHESTRATOR, load_instructions, specialist_names

    text = load_instructions("orchestrator.md")
    assert ORCHESTRATOR == "triage-orchestrator"
    assert specialist_names() == ["intake", "urgency", "routing", "safety"]
    assert "do not wait" in text
    assert "lookup_clinical_terms" in load_instructions("intake.md")


def test_output_screen_is_skipped_without_an_endpoint() -> None:
    from triage.foundry.shield import screen_output

    assert screen_output("rest at home", "") is None


def test_mcp_tool_stores_auth_on_a_project_connection() -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "deploy_foundry.py"
    spec = importlib.util.spec_from_file_location("deploy_foundry", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    tool = module._mcp_tool("https://example.test/mcp", "triage-mcp", ("lookup_clinical_terms",))
    payload = tool.as_dict()

    assert payload["project_connection_id"] == "triage-mcp"
    assert payload["server_url"] == "https://example.test/mcp"
    assert "headers" not in payload
    assert "token" not in str(payload)
    assert module._parse_model_findings('note {"urgency": "standard"}')["urgency"] == "standard"
    assert module._parse_model_findings("no json here") is None
    a2a = module._a2a_tool("triage-a2a-intake")
    assert a2a.as_dict()["project_connection_id"] == "triage-a2a-intake"
    assert "base_url" not in a2a.as_dict()


def test_golden_set_matches_the_local_rules() -> None:
    results = asyncio.run(evaluate_cases(settings=Settings()))

    assert results
    assert all(result.passed for result in results), results
