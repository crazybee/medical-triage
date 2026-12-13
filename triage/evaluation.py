"""Score triage decisions against a golden JSONL set."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .models import TriageDecision, TriageRequest
from .runtime import execute

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CASES = ROOT / "eval" / "cases.jsonl"


@dataclass
class CaseResult:
    """One golden case after it has been run."""

    patient_id: str
    passed: bool
    mismatches: list[str] = field(default_factory=list)


def load_cases(path: Path | None = None) -> list[dict]:
    """Read JSON objects, one per line. Blank lines are skipped."""
    cases: list[dict] = []
    for line in (path or DEFAULT_CASES).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            cases.append(json.loads(stripped))
    return cases


def mismatches(decision: TriageDecision, expect: dict) -> list[str]:
    """Compare the fields the golden case names. Extra response fields are ignored."""
    found: list[str] = []
    if "urgency" in expect and decision.urgency.value != expect["urgency"]:
        found.append(f"urgency {decision.urgency.value} != {expect['urgency']}")
    if "specialty" in expect and decision.specialty != expect["specialty"]:
        found.append(f"specialty {decision.specialty} != {expect['specialty']}")
    if (
        "escalation_required" in expect
        and decision.escalation_required != expect["escalation_required"]
    ):
        found.append(
            f"escalation_required {decision.escalation_required} != {expect['escalation_required']}"
        )
    return found


async def evaluate_cases(
    cases: list[dict] | None = None,
    settings: Settings | None = None,
    *,
    path: Path | None = None,
) -> list[CaseResult]:
    """Run each case through the selected runtime."""
    settings = settings or Settings()
    selected = cases if cases is not None else load_cases(path)
    results: list[CaseResult] = []
    for case in selected:
        request = TriageRequest(
            patient_id=case["patient_id"],
            symptoms=case["symptoms"],
            age=case.get("age"),
            gender=case.get("gender"),
            channel=case.get("channel", "web"),
            history=list(case.get("history") or []),
        )
        decision = await execute(request, settings)
        gaps = mismatches(decision, case.get("expect") or {})
        results.append(
            CaseResult(patient_id=request.patient_id, passed=not gaps, mismatches=gaps)
        )
    return results
