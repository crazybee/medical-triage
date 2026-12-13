"""Application entry point: ``python app.py`` or ``uvicorn app:app``."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI

from triage.api import router
from triage.config import get_settings

settings = get_settings()

app = FastAPI(
    title="Multi-Agent Triage API",
    version="0.1.0",
    description=(
        "A deterministic multi-agent pipeline (intake, urgency, routing, safety "
        "review) that turns a free-text symptom description into a triage "
        "decision with a full audit trail."
    ),
)
app.include_router(router)


@app.get("/health", tags=["ops"])
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok", "service": settings.app_name}


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.log_level.lower(),
    )
