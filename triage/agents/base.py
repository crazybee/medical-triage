"""Agent base class and the mutable context shared down the pipeline."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from ..models import AgentTrace, TriageRequest


class TriageContext:
    """State handed from one agent to the next.

    Agents read earlier findings and contribute their own via the dict they
    return; the orchestrator merges everything into ``findings``.
    """

    def __init__(self, request: TriageRequest) -> None:
        self.request = request
        self.findings: dict[str, Any] = {}
        self.trace: list[AgentTrace] = []

    def set(self, key: str, value: Any) -> None:
        self.findings[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.findings.get(key, default)


class BaseAgent(ABC):
    """A single responsibility in the triage pipeline.

    Subclasses implement :meth:`handle` and return the findings they contribute.
    An optional ``_notes`` key is recorded on the trace instead of the findings.
    """

    name: str = "agent"

    @abstractmethod
    def handle(self, ctx: TriageContext) -> dict[str, Any]:
        """Inspect the context and return findings for downstream agents."""

    def run(self, ctx: TriageContext) -> None:
        started = time.perf_counter()
        findings = dict(self.handle(ctx) or {})
        duration_ms = (time.perf_counter() - started) * 1000

        notes = str(findings.pop("_notes", ""))
        ctx.findings.update(findings)
        ctx.trace.append(
            AgentTrace(
                agent=self.name,
                duration_ms=round(duration_ms, 2),
                notes=notes,
                data=dict(findings),
            )
        )
