# multi-agent-triage

A demo clinical triage API. It is a FastAPI service with two runtimes and the same `POST /v1/triage` contract.

- `TRIAGE_RUNTIME=local` (the default) runs intake, urgency, routing, and safety review in this process. Every rule is in `triage/policy.py`. No API keys and no Azure calls.
- `TRIAGE_RUNTIME=foundry` screens the text, calls the `triage-orchestrator` prompt agent in a Microsoft Foundry project, then applies those rules again. The orchestrator calls `intake`, `urgency`, `routing`, and `safety` inside the project. The API does not run those four specialists itself.

The hosted release uses Foundry mode, model deployment `gpt-4.1-mini`, a scale-to-zero Container App, and Content Safety F0. There is no Application Insights and no Azure AI Search.

> Not a medical device. This is a practice workflow, not clinical advice.

## Workflow

Local mode runs the four roles in order in this process: intake, urgency, routing, then safety review.

Foundry mode is the path the container runs:

```mermaid
flowchart TD
  caller[Caller] --> triage["POST /v1/triage"]
  triage --> inputShield[Shield symptom text]
  inputShield -->|blocked| overlay[Rule overlay]
  inputShield -->|clear| orchestrator[triage-orchestrator]
  orchestrator --> intake[intake]
  intake --> lookup[lookup_clinical_terms]
  lookup --> policy["triage/policy.py"]
  intake --> urgency[urgency]
  intake --> routing[routing]
  routing --> search[search_guidelines]
  search --> knowledge["knowledge/*.md"]
  urgency --> safety[safety]
  routing --> safety
  safety --> outputShield[Shield the model answer]
  outputShield --> overlay
  overlay --> decision[Decision]
```

Intake runs first. Urgency and routing are both called after intake, without waiting for each other. Routing searches the guideline notes. Safety sees the earlier JSON and is the only specialist output returned to the API. The overlay then keeps red flags at emergency, asks a clinician to confirm an emergency, and escalates when confidence is below `0.6` or the history is high risk.

`channel` is recorded on the request and copied into the Foundry prompt. The local rules do not branch on it. The default is `web`.

`lookup_clinical_terms` and `search_guidelines` are MCP tools on `POST /mcp`. Foundry calls that URL with `Authorization: Bearer <TRIAGE_MCP_TOKEN>`. The release stores the token as a Container App secret and as the `triage-mcp` project connection. Callers of `POST /v1/triage` do not send it.

## Quick start

From the repository root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

pytest          # run the test suite
python app.py   # serve on http://127.0.0.1:8000
```

Interactive API docs: <http://127.0.0.1:8000/docs>. The default example is the p-100 encounter below.

Try it without the server: `python scripts/smoke.py`

Score the checked-in cases: `python scripts/evaluate.py`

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

Local mode answers from the phrase lists. Slurred speech and face drooping are emergency terms, the specialty is neurology, and an anticoagulant is high-risk history, so the case is escalated for a clinician:

```json
{
  "patient_id": "p-100",
  "urgency": "emergency",
  "specialty": "neurology",
  "rationale": "red-flag symptom(s): slurred speech, face drooping | review: emergency dispositions always need clinician confirmation; high-risk history: anticoagulant",
  "actions": ["Call your local emergency number (e.g. 112 / 911) now", "A clinician must confirm the emergency disposition immediately"],
  "confidence": 0.93,
  "escalation_required": true,
  "reviewed": true,
  "correlation_id": "7c1e0c2a-1b4d-4e0a-9c3f-6a8b2d4e5f70",
  "trace": [{"agent": "intake", "duration_ms": 0.21, "notes": "matched 2 clinical term(s)"}],
  "created_at": "2026-12-10T10:00:00Z"
}
```

Foundry mode returns the safety agent's rationale, then appends the same review notes. The trace names `triage-orchestrator` and `safety_review`. A blocked or failed content-safety check skips the model, keeps the rule urgency, and sets confidence to `0`.

`GET /health` returns `status`, `service`, `runtime` (`local` or `foundry`), `content_safety` (`on` or `off`), and `foundry_agent` when the runtime is Foundry.

Missing Foundry settings return 503. A rejected request returns 422.

## Knowledge and ground truth

| Source | What it controls |
| --- | --- |
| `triage/policy.py` | Phrase lists for urgency, specialty, high-risk history, and actions. `lookup_clinical_terms` returns only these matches. |
| `knowledge/*.md` | Guideline notes. `search_guidelines` ranks them by word overlap and returns a short snippet. The image build includes this folder. |
| `agents/*.md` | Instructions published to the five Foundry agents. They tell the model to call the tools and to return JSON. |
| `eval/cases.jsonl` | Labeled cases for `scripts/evaluate.py`. Each line has a request and the expected urgency, specialty, and escalation flag. |

The overlay has the last word on emergency, clinician confirmation, and low confidence. Editing a prompt or a guideline file does not turn a red flag into a routine case.

## Future work

The phrase lists and markdown notes in this repository are lab fixtures so the demo can run without another service. In a production environment, the knowledge an agent retrieves should come from a source the clinical owner maintains and can stand behind: a reviewed guideline corpus, with a named publisher, a version, and an effective date. Foundry file search or a Foundry IQ index is the attachment point for that corpus, and the agent should cite the passage it used.

The safety decision stays outside that corpus. Red-flag rules, clinician confirmation, and the labeled cases in `eval/cases.jsonl` remain a separate control, updated by the same clinical owner when the source material changes.

## Foundry mode

```powershell
$env:TRIAGE_RUNTIME = "foundry"
$env:FOUNDRY_PROJECT_ENDPOINT = "https://<your-resource-name>.services.ai.azure.com/api/projects/<your-project-name>"
$env:FOUNDRY_MODEL = "gpt-4.1-mini"
$env:FOUNDRY_AGENT_NAME = "triage-orchestrator"
.venv\Scripts\python.exe app.py
```

Sign in with `az login` on your PC. The hosted container uses its system-assigned identity. That identity needs **Foundry User** on the Foundry account so it can call the orchestrator. Cognitive Services OpenAI User is not enough for an agent call.

When `CONTENT_SAFETY_ENDPOINT` is set, symptom text and the model answer are screened for prompt attacks with `azure-ai-contentsafety` 1.1.0b1 or newer. Clinical self-harm wording is not what the shield blocks. An empty endpoint skips the check.

The release creates the specialists, the orchestrator, the MCP connection, and one Remote A2A connection per specialist (`triage-a2a-intake`, `triage-a2a-urgency`, `triage-a2a-routing`, `triage-a2a-safety`). Those connections use the agent identity. The orchestrator is granted Foundry Agent Consumer on each specialist.

## GitHub Actions

`.github/workflows/ci.yml` runs `pytest` on push and pull request. It does not log in to Azure.

`.github/workflows/release.yml` runs on push to `main` or `master`, and when started by hand. The job uses the GitHub environment `production`. It signs in with OIDC and deploys:

- resource group `rg-triage-demo`, in the same region as the Foundry account
- Azure Container Registry Basic
- Container Apps environment `triage-env` and app `triage-api` (external ingress, port 8000, minimum replicas 0)
- Content Safety account `triage-content-safety` on the F0 SKU
- the five prompt agents, their connections, and a smoke call to the orchestrator

The workflow reads these repository variables. Keep the real values there:

| Variable | Example |
| --- | --- |
| `FOUNDRY_PROJECT_ENDPOINT` | `https://<your-resource-name>.services.ai.azure.com/api/projects/<your-project-name>` |
| `FOUNDRY_ACCOUNT` | `<your-foundry-resource-name>` |
| `FOUNDRY_RESOURCE_GROUP` | `<resource-group-that-holds-the-foundry-account>` |
| `ACR_NAME` | `<globally-unique-registry-name>` |

`FOUNDRY_MODEL` is `gpt-4.1-mini` in the workflow. The model deployment is not created by the release.

Repository secrets: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`.

The federated credential must match the token for environment `production`. When GitHub puts unique identifiers in the subject, it looks like `repo:<org>@<org-id>/<repo>@<repo-id>:environment:production`. A subject that only names the repository and branch will not match this job.

The GitHub app needs Contributor and User Access Administrator on `rg-triage-demo`, and Foundry User plus permission to assign roles on the Foundry account. The host script grants the container identity AcrPull, Cognitive Services OpenAI User, Foundry User on the Foundry account, and Cognitive Services User on the Content Safety account.

## Layout

| Path | Purpose |
| --- | --- |
| `app.py` | FastAPI app, `/health`, `uvicorn` entry point |
| `triage/api.py` | `POST /v1/triage` |
| `triage/mcp_http.py` | Bearer-protected `POST /mcp` |
| `triage/models.py` | Request, decision, and trace contracts |
| `triage/policy.py` | Red-flag terms, specialty tables, action text |
| `triage/agents/` | Local intake, urgency, routing, and safety review |
| `triage/orchestrator.py` | Local ordering and decision assembly |
| `triage/runtime.py` | Chooses local rules or Foundry |
| `triage/foundry/` | Orchestrator client, shield, parser, and rule overlay |
| `agents/` | Foundry prompt-agent instructions |
| `knowledge/` | Guideline notes copied into the image |
| `eval/cases.jsonl` | Golden cases for `scripts/evaluate.py` |
| `scripts/release_host.sh` | Container image, registry, Content Safety, and roles |
| `scripts/deploy_foundry.py` | Agents, MCP connection, A2A connections, and smoke call |
| `tests/` | Pipeline, HTTP contract, and offline Foundry tests |

## Adding a local agent

Implement `BaseAgent.handle` and append it to `TriagePipeline(agents=[...])`. Return a dict of findings. A `_notes` key is stored on the trace. Agents must not downgrade an emergency. `SafetyReviewAgent` stays last.

A new Foundry specialist is a markdown file under `agents/`, an entry in `agents/catalog.py`, and a republish from the release workflow.

## Configuration

Copy `.env.example` to `.env`:

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRIAGE_RUNTIME` | `local` | `local` rules, or `foundry` to call the orchestrator |
| `TRIAGE_MIN_CONFIDENCE` | `0.6` | Below this, a human reviews the decision |
| `TRIAGE_REQUIRE_HUMAN_FOR_EMERGENCY` | `true` | Emergencies always need clinician sign-off |
| `TRIAGE_LOG_LEVEL` | `INFO` | Uvicorn log level |
| `FOUNDRY_PROJECT_ENDPOINT` | empty | Foundry project endpoint. Required for `foundry` |
| `FOUNDRY_MODEL` | empty | Chat deployment name, `gpt-4.1-mini` in the release |
| `FOUNDRY_AGENT_NAME` | `triage-orchestrator` | Agent the API calls |
| `TRIAGE_MCP_TOKEN` | empty | Bearer token required by `POST /mcp` |
| `CONTENT_SAFETY_ENDPOINT` | empty | When set, screen text for prompt attacks |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | empty | When set, export traces. The release leaves this empty |
