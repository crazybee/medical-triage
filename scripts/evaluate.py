"""Score the golden set with the runtime selected in the environment.

Usage:
    python scripts/evaluate.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from triage.config import get_settings  # noqa: E402
from triage.evaluation import evaluate_cases  # noqa: E402


def main() -> None:
    settings = get_settings()
    results = asyncio.run(evaluate_cases(settings=settings))
    failed = 0
    for result in results:
        if result.passed:
            print(f"pass  {result.patient_id}")
            continue
        failed += 1
        print(f"fail  {result.patient_id}: {'; '.join(result.mismatches)}")
    print(f"{len(results) - failed}/{len(results)} passed ({settings.runtime})")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
