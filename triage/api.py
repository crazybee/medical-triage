"""HTTP surface for the pipeline."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from .models import TriageDecision, TriageRequest
from .orchestrator import TriagePipeline

router = APIRouter(prefix="/v1", tags=["triage"])
pipeline = TriagePipeline()


@router.post(
    "/triage",
    response_model=TriageDecision,
    summary="Triage a single patient encounter",
)
def create_triage(payload: TriageRequest) -> TriageDecision:
    """Run intake -> urgency -> routing -> safety review for one request."""
    try:
        return pipeline.run(payload)
    except ValueError as exc:  # defensive: a broken rule should not 500
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"triage pipeline rejected the request: {exc}",
        ) from exc
