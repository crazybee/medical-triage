"""Select the local rule pipeline or the in-process Foundry workflow."""

from __future__ import annotations

from uuid import uuid4

from .config import Settings, get_settings
from .models import TriageDecision, TriageRequest
from .orchestrator import TriagePipeline


def _stamp(decision: TriageDecision, correlation_id: str) -> TriageDecision:
    for step in decision.trace:
        step.data.setdefault("correlation_id", correlation_id)
    return decision.model_copy(update={"correlation_id": correlation_id})


async def execute(
    request: TriageRequest,
    settings: Settings | None = None,
) -> TriageDecision:
    """Run one triage request and attach a correlation id.

    Local mode never imports the Foundry SDK. Foundry mode is loaded on first use.
    """
    settings = settings or get_settings()
    correlation_id = str(uuid4())

    if settings.runtime == "local":
        return _stamp(TriagePipeline().run(request), correlation_id)

    if settings.runtime == "foundry":
        from .foundry.pipeline import run_foundry_triage

        return await run_foundry_triage(request, settings, correlation_id)

    raise ValueError(f"TRIAGE_RUNTIME must be local or foundry, got {settings.runtime!r}")
