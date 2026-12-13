"""Names and instruction files for the Foundry prompt agents.

The orchestrator is the only agent the API calls. It reaches the specialists
through Foundry connected-agent (A2A) tools, so the handoff stays in the project.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent

ORCHESTRATOR = "triage-orchestrator"

# Specialists are created before the orchestrator so their endpoints exist.
SPECIALISTS: tuple[dict[str, object], ...] = (
    {
        "name": "intake",
        "file": "intake.md",
        "mcp_tools": ("lookup_clinical_terms",),
    },
    {
        "name": "urgency",
        "file": "urgency.md",
        "mcp_tools": (),
    },
    {
        "name": "routing",
        "file": "routing.md",
        "mcp_tools": ("search_guidelines",),
    },
    {
        "name": "safety",
        "file": "safety.md",
        "mcp_tools": (),
    },
)


def load_instructions(filename: str) -> str:
    """Read one agent instruction file."""
    shared = (ROOT / "_shared.md").read_text(encoding="utf-8").strip()
    body = (ROOT / filename).read_text(encoding="utf-8").strip()
    return f"{shared}\n\n{body}"


def specialist_names() -> list[str]:
    """Agent names the orchestrator is allowed to call."""
    return [str(item["name"]) for item in SPECIALISTS]


def agent_endpoint(project_endpoint: str, name: str) -> str:
    """Base URL Foundry publishes for one agent."""
    return project_endpoint.rstrip("/") + f"/agents/{name}/endpoint"
