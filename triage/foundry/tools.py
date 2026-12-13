"""Tools the Foundry agents can call.

The functions here are plain Python. Agent Framework wrappers are applied only
when a Foundry workflow is built, so tests can call them with no Azure SDK.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..agents import IntakeAgent, UrgencyAgent
from ..agents.base import TriageContext
from ..models import TriageRequest, Urgency

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
_TOKEN = re.compile(r"[a-z0-9']+")


def safe_lookup(
    symptoms: str,
    history: list[str] | None = None,
    age: int | None = None,
    gender: str | None = None,
) -> dict[str, Any]:
    """Match symptom text against the demo phrase list.

    Failures return ``{"ok": false}`` instead of raising, so the caller can
    force a human review.
    """
    try:
        cleaned = " ".join((symptoms or "").split())
        if len(cleaned) < 3:
            raise ValueError("symptoms must be at least 3 characters")
        request = TriageRequest(
            patient_id="lookup",
            symptoms=cleaned,
            age=age,
            gender=gender,
            history=list(history or []),
        )
        ctx = TriageContext(request)
        IntakeAgent().run(ctx)
        UrgencyAgent().run(ctx)
        urgency = Urgency(ctx.get("urgency", Urgency.STANDARD))
        return {
            "ok": True,
            "matched_terms": list(ctx.get("matched_terms", [])),
            "high_risk_history": list(ctx.get("high_risk_history", [])),
            "age": ctx.get("age"),
            "gender": ctx.get("gender"),
            "pregnancy_status_unknown": bool(ctx.get("pregnancy_status_unknown")),
            "rule_urgency": urgency.value,
            "rule_confidence": ctx.get("confidence"),
            "rationale": ctx.get("rationale"),
        }
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def search_local(query: str, root: Path | None = None, limit: int = 3) -> list[dict[str, Any]]:
    """Rank demo guideline files by how often the query words appear."""
    folder = root or KNOWLEDGE_DIR
    tokens = [token for token in _TOKEN.findall(query.lower()) if len(token) > 2]
    hits: list[dict[str, Any]] = []
    if not tokens or not folder.is_dir():
        return hits
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        haystack = text.lower()
        score = sum(haystack.count(token) for token in tokens)
        if score <= 0:
            continue
        hits.append({"source": path.name, "score": score, "snippet": text.strip()[:500]})
    hits.sort(key=lambda item: (-int(item["score"]), str(item["source"])))
    return hits[:limit]


def query_guidelines(
    query: str,
    *,
    endpoint: str = "",
    index: str = "",
    root: Path | None = None,
) -> dict[str, Any]:
    """Search local guideline files, or Azure AI Search when an endpoint is set."""
    try:
        cleaned = " ".join((query or "").split())
        if len(cleaned) < 2:
            raise ValueError("query must be at least 2 characters")
        if endpoint:
            return _search_azure(cleaned, endpoint, index or "triage-guidelines")
        return {"ok": True, "provider": "local", "hits": search_local(cleaned, root)}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _search_azure(query: str, endpoint: str, index: str) -> dict[str, Any]:
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient

    client = SearchClient(
        endpoint=endpoint,
        index_name=index,
        credential=DefaultAzureCredential(),
    )
    hits: list[dict[str, Any]] = []
    for item in client.search(search_text=query, top=3):
        source = item.get("source") or item.get("id") or index
        snippet = item.get("content") or item.get("snippet") or ""
        hits.append({"source": str(source), "snippet": str(snippet)[:500]})
    return {"ok": True, "provider": "azure_search", "hits": hits}
