# multi-agent-triage

A small, deterministic **multi-agent clinical triage** pipeline exposed as a
FastAPI service. Four specialised agents hand work down the line and leave a
full audit trail:

```
intake ──▶ urgency ──▶ routing ──▶ safety review ──▶ decision
  │           │            │              │
  │           │            │              └─ human-in-the-loop guardrails
  │           │            └─ specialty + patient next steps
  │           └─ one of emergency / urgent / standard / self_care
  └─ normalised text + matched clinical phrases
```

It runs offline with no API keys: every rule lives in `triage/policy.py` so a
clinician can review it in one place. Agents are swappable, so an LLM-backed
implementation can be dropped in later without touching the API.

> Not a medical device. This is a starting point for a triage workflow, not
> clinical advice.

## Quick start

From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

pytest          # run the test suite
python app.py   # serve on http://127.0.0.1:8000
```

Interactive API docs: <http://127.0.0.1:8000/docs>

## API

`POST /v1/triage`

```json
{
  "patient_id": "p-100",
  "symptoms": "Sudden slurred speech and face drooping",
  "age": 66,
  "channel": "web",
  "history": ["takes an anticoagulant"]
}
```

```json
{
  "patient_id": "p-100",
  "urgency": "emergency",
  "specialty": "neurology",
  "rationale": "red-flag symptom(s): slurred speech, face drooping | review: emergency dispositions always need clinician confirmation; high-risk history: anticoagulant",
  "actions": ["Call your local emergency number (e.g. 112 / 911) now", "..."],
  "confidence": 0.93,
  "escalation_required": true,
  "reviewed": true,
  "trace": [{"agent": "intake", "duration_ms": 0.21, "notes": "matched 2 clinical term(s)"}],
  "created_at": "2026-12-10T10:00:00Z"
}
```

`GET /health` returns a liveness probe.

Try it without the server: `python scripts/smoke.py`

## Layout

| Path | Purpose |
| --- | --- |
| `app.py` | FastAPI app, `/health`, `uvicorn` entry point |
| `triage/models.py` | Pydantic contracts: request, decision, trace |
| `triage/policy.py` | Red-flag terms, specialty tables, action text |
| `triage/agents/` | `intake`, `urgency`, `routing`, `safety_review` |
| `triage/orchestrator.py` | Ordering, merging, decision assembly |
| `triage/api.py` | HTTP router |
| `triage/config.py` | Env-driven settings |
| `tests/` | Pipeline and HTTP contract tests |

## Adding an agent

Implement `BaseAgent.handle` and append it to `TriagePipeline(agents=[...])`.
Return a dict of findings; a `_notes` key is recorded on the trace instead of
the findings. Agents must never downgrade an emergency.

## Configuration

Copy `.env.example` to `.env`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRIAGE_MIN_CONFIDENCE` | `0.6` | Below this, a human reviews the decision |
| `TRIAGE_REQUIRE_HUMAN_FOR_EMERGENCY` | `true` | Emergencies always need clinician sign-off |
| `TRIAGE_LOG_LEVEL` | `INFO` | Uvicorn log level |

## Swapping in LLM agents

The pipeline only depends on `BaseAgent`, so an LLM agent can sit next to the
rule-based ones:

```python
class LlmUrgencyAgent(BaseAgent):
    name = "urgency"

    def handle(self, ctx):
        # call your model, then return the same keys the rule agent returns
        return {"urgency": ..., "confidence": ..., "rationale": ...}
```

Keep `SafetyReviewAgent` last: it is what enforces the guardrails regardless of
which agents produced the draft.
