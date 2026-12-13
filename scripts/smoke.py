"""Print a full triage decision for a sample request.

Usage:
    python scripts/smoke.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from triage import TriagePipeline, TriageRequest  # noqa: E402

REQUEST = TriageRequest(
    patient_id="demo-001",
    symptoms="Woke up with crushing chest pain and shortness of breath, sweating",
    age=58,
    channel="chat",
    history=["high blood pressure"],
)


def main() -> None:
    decision = TriagePipeline().run(REQUEST)
    print(json.dumps(decision.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
