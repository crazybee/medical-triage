"""Multi-agent clinical triage pipeline.

The package is split into four layers:

- ``models``          shared Pydantic contracts (request, decision, trace)
- ``policy``          clinical rules and keyword tables used by the agents
- ``agents``          one small agent per responsibility
- ``orchestrator``    runs the agents in order and assembles the decision
- ``runtime``         local rules, or the in-process Foundry workflow
"""

from .models import (
    AgentTrace,
    Channel,
    TriageDecision,
    TriageRequest,
    Urgency,
)
from .orchestrator import TriagePipeline

__all__ = [
    "AgentTrace",
    "Channel",
    "TriageDecision",
    "TriagePipeline",
    "TriageRequest",
    "Urgency",
]
