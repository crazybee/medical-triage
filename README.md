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

Two runtimes share the same HTTP contract:

- `TRIAGE_RUNTIME=local` (the default) is offline. Every rule lives in
  `triage/policy.py`. No API keys and no Azure calls.
- `TRIAGE_RUNTIME=foundry` runs the same four roles in-process with Microsoft
  Agent Framework against a Foundry project, then applies those rules again so
  a model cannot clear a red flag.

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
  "correlation_id": "7c1e0c2a-1b4d-4e0a-9c3f-6a8b2d4e5f70",
  "trace": [{"agent": "intake", "duration_ms": 0.21, "notes": "matched 2 clinical term(s)"}],
  "created_at": "2026-12-10T10:00:00Z"
}
```

`GET /health` returns a liveness probe and the active runtime (`local` or `foundry`).

Try it without the server: `python scripts/smoke.py`

Score the checked-in cases: `python scripts/evaluate.py`

## Foundry mode

Foundry mode does not run the four specialists in this process. It calls the
`triage-orchestrator` prompt agent in your Foundry project. That agent calls
`intake`, `urgency`, `routing`, and `safety` as connected agents (A2A) inside
the project. Urgency and routing are both called after intake. The API then
applies the same rule overlay as local mode.

`POST /mcp` serves the phrase-lookup and guideline tools. It rejects requests
that do not send `Authorization: Bearer <TRIAGE_MCP_TOKEN>`.

```powershell
$env:TRIAGE_RUNTIME = "foundry"
$env:FOUNDRY_PROJECT_ENDPOINT = "https://<your-resource-name>.services.ai.azure.com/api/projects/<your-project-name>"
$env:FOUNDRY_MODEL = "gpt-4.1-mini"
$env:FOUNDRY_AGENT_NAME = "triage-orchestrator"
.venv\Scripts\python.exe app.py
```

Sign in with `az login` on your PC. The hosted container uses its managed
identity instead. Foundry and the API stay on the public internet so your PC
and the agents' tool calls can both reach them. The boundary is that identity
and the MCP bearer token, not a private network.

`/health` reports `runtime` and whether `content_safety` is `on`. When
`CONTENT_SAFETY_ENDPOINT` is set, symptom text and the model answer are screened
for prompt attacks. Clinical self-harm wording is not blocked.

If Foundry settings are missing, the API returns 503. `TRIAGE_RUNTIME=local`
does not call the project.

## GitHub Actions

`.github/workflows/ci.yml` runs `pytest` and does not log in to Azure.

`.github/workflows/release.yml` runs on push to `main` or `master`, and when
started by hand. It signs in with OIDC and deploys:

- resource group `rg-triage-demo`
- Azure Container Registry Basic (about $5 per month; this is the main new cost)
- a scale-to-zero Container App
- Content Safety F0 (free tier)
- the five prompt agents and a smoke call to the orchestrator

Container Apps idle usage stays in the consumption free grant for a light demo.
There is no Application Insights and no Azure AI Search.

The workflow reads these repository variables. Keep the real values there:

| Variable | Example |
| --- | --- |
| `FOUNDRY_PROJECT_ENDPOINT` | `https://<your-resource-name>.services.ai.azure.com/api/projects/<your-project-name>` |
| `FOUNDRY_ACCOUNT` | `<your-foundry-resource-name>` |
| `FOUNDRY_RESOURCE_GROUP` | `<resource-group-that-holds-the-foundry-account>` |
| `ACR_NAME` | `<globally-unique-registry-name>` |

Before the first release, create a GitHub OIDC app once (the workflow cannot
log in before this exists) and store `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, and
`AZURE_SUBSCRIPTION_ID` as repository secrets:

```powershell
az ad app create --display-name triage-github
# federated credential subject, matching the branch you release from:
# repo:<org>/<repo>:ref:refs/heads/master
# or repo:<org>/<repo>:ref:refs/heads/main
# grant the app Contributor on the subscription or on rg-triage-demo
```

The service remains a demo, not a medical device. Image generation, speech,
fine-tuning, and private networking are still outside this lab.

## Layout

| Path | Purpose |
| --- | --- |
| `app.py` | FastAPI app, `/health`, `uvicorn` entry point |
| `triage/models.py` | Pydantic contracts: request, decision, trace |
| `triage/policy.py` | Red-flag terms, specialty tables, action text |
| `triage/agents/` | `intake`, `urgency`, `routing`, `safety_review` |
| `triage/orchestrator.py` | Ordering, merging, decision assembly |
| `triage/runtime.py` | Chooses local rules or the Foundry workflow |
| `triage/foundry/` | Orchestrator client, tools, safety overlay |
| `triage/mcp_http.py` | Bearer-protected MCP tools for the Foundry agents |
| `agents/` | Prompt-agent instructions and the orchestrator graph |
| `knowledge/` | Demo guideline snippets for search |
| `eval/cases.jsonl` | Golden cases for `scripts/evaluate.py` |
| `triage/api.py` | HTTP router |
| `triage/config.py` | Env-driven settings |
| `tests/` | Pipeline, HTTP contract, and offline Foundry tests |

## Adding an agent

Implement `BaseAgent.handle` and append it to `TriagePipeline(agents=[...])`.
Return a dict of findings; a `_notes` key is recorded on the trace instead of
the findings. Agents must never downgrade an emergency.

## Configuration

Copy `.env.example` to `.env`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRIAGE_RUNTIME` | `local` | `local` rules, or `foundry` for the Agent Framework path |
| `TRIAGE_MIN_CONFIDENCE` | `0.6` | Below this, a human reviews the decision |
| `TRIAGE_REQUIRE_HUMAN_FOR_EMERGENCY` | `true` | Emergencies always need clinician sign-off |
| `TRIAGE_LOG_LEVEL` | `INFO` | Uvicorn log level |
| `FOUNDRY_PROJECT_ENDPOINT` | empty | Foundry project endpoint. Required for `foundry` |
| `FOUNDRY_MODEL` | empty | Chat deployment name. Required for `foundry` |
| `FOUNDRY_AGENT_NAME` | `triage-orchestrator` | Foundry agent the API calls |
| `TRIAGE_MCP_TOKEN` | empty | Bearer token required by `POST /mcp` |
| `AZURE_SEARCH_ENDPOINT` | empty | When set, guideline search uses this index |
| `CONTENT_SAFETY_ENDPOINT` | empty | When set, screen symptom text for prompt attacks |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | empty | When set, export Foundry traces |

## Swapping in another local agent

The rule pipeline only depends on `BaseAgent`, so a local stand-in can sit next
to the rule-based ones:

```python
class LlmUrgencyAgent(BaseAgent):
    name = "urgency"

    def handle(self, ctx):
        # call your model, then return the same keys the rule agent returns
        return {"urgency": ..., "confidence": ..., "rationale": ...}
```

Keep `SafetyReviewAgent` last: it is what enforces the guardrails regardless of
which agents produced the draft. Foundry mode does this itself after the model
workflow returns.
