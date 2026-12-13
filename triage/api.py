"""HTTP surface for the pipeline."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from .foundry.errors import FoundryConfigError
from .models import TriageDecision, TriageRequest
from .runtime import execute

router = APIRouter(prefix="/v1", tags=["triage"])


@router.post(
    "/triage",
    response_model=TriageDecision,
    summary="Triage a single patient encounter",
)
async def create_triage(payload: TriageRequest) -> TriageDecision:
    """Run intake, urgency, routing, and safety review for one request.

    ``TRIAGE_RUNTIME=local`` uses the rule pipeline. ``foundry`` calls a Foundry
    project in-process and then applies the same safety rules.
    """
    try:
        return await execute(payload)
    except FoundryConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except ValueError as exc:  # defensive: a broken rule should not 500
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"triage pipeline rejected the request: {exc}",
        ) from exc
