"""Foundry runtime: call the project orchestrator, then apply the rule overlay."""

from __future__ import annotations

import asyncio
import logging

from ..config import Settings
from ..models import TriageDecision, TriageRequest
from .errors import FoundryConfigError
from .invoke import invoke_orchestrator
from .overlay import apply_rule_overlay
from .parser import parse_model_findings
from .shield import screen_output, screen_symptoms
from .tracing import configure_tracing

logger = logging.getLogger(__name__)


def _require_foundry_settings(settings: Settings) -> None:
    if settings.foundry_project_endpoint and settings.foundry_model and settings.foundry_agent_name:
        return
    raise FoundryConfigError(
        "Foundry runtime requires FOUNDRY_PROJECT_ENDPOINT, FOUNDRY_MODEL, and "
        "FOUNDRY_AGENT_NAME. Sign in with Azure CLI (az login) or a managed identity. "
        "Set TRIAGE_RUNTIME=local to use the rule pipeline."
    )


def _screen(text: str, endpoint: str, screener) -> str | None:
    if not endpoint:
        return None
    try:
        return screener(text, endpoint)
    except Exception as exc:
        logger.warning("content safety check failed closed: %s", exc)
        return f"content safety check failed: {exc}"


async def run_foundry_triage(
    request: TriageRequest,
    settings: Settings,
    correlation_id: str,
) -> TriageDecision:
    """Invoke the Foundry orchestrator, then force the deterministic safety rules."""
    _require_foundry_settings(settings)
    tracing_note = configure_tracing(settings.applicationinsights_connection_string)

    blocked = _screen(request.symptoms, settings.content_safety_endpoint, screen_symptoms)
    if blocked:
        return apply_rule_overlay(
            request,
            None,
            settings=settings,
            correlation_id=correlation_id,
            blocked_reason=blocked,
            tracing_note=tracing_note,
        )

    text = await asyncio.to_thread(invoke_orchestrator, settings, request, correlation_id)
    output_block = _screen(text, settings.content_safety_endpoint, screen_output)
    if output_block:
        return apply_rule_overlay(
            request,
            None,
            settings=settings,
            correlation_id=correlation_id,
            blocked_reason=output_block,
            tracing_note=tracing_note,
        )

    return apply_rule_overlay(
        request,
        parse_model_findings(text),
        settings=settings,
        correlation_id=correlation_id,
        agent_messages=[(settings.foundry_agent_name, text)],
        tracing_note=tracing_note,
    )
