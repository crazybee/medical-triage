"""Application entry point: ``python app.py`` or ``uvicorn app:app``."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI

from triage.api import router
from triage.config import get_settings
from triage.mcp_http import router as mcp_router

settings = get_settings()

app = FastAPI(
    title="Multi-Agent Triage API",
    version="0.1.0",
    description=(
        "Multi-agent triage (intake, urgency, routing, safety review). "
        "Local mode is a deterministic rule pipeline. Foundry mode calls the "
        "triage orchestrator in a Microsoft Foundry project, then applies the "
        "same safety rules. Specialist agents coordinate inside that project."
    ),
)
app.include_router(router)
app.include_router(mcp_router)


@app.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    """Liveness probe."""
    safety = "on" if settings.content_safety_endpoint else "off"
    return {
        "status": "ok",
        "service": settings.app_name,
        "runtime": settings.runtime,
        "content_safety": safety,
        "foundry_agent": settings.foundry_agent_name if settings.runtime == "foundry" else "",
    }


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.log_level.lower(),
    )
