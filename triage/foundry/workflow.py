"""Build and run the sequential Foundry workflow.

Agent Framework is imported inside these functions so local mode never loads it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..models import TriageRequest
from .prompts import load_prompts, render_case
from .tools import query_guidelines, safe_lookup


@dataclass
class ToolLog:
    """Failures recorded while agents call tools."""

    failures: list[str] = field(default_factory=list)


def build_client(settings: Settings) -> Any:
    """Chat client for the Foundry project. Uses DefaultAzureCredential."""
    from agent_framework.foundry import FoundryChatClient
    from azure.identity import DefaultAzureCredential

    return FoundryChatClient(
        project_endpoint=settings.foundry_project_endpoint,
        model=settings.foundry_model,
        credential=DefaultAzureCredential(),
    )


def build_agents(
    client: Any,
    request: TriageRequest,
    settings: Settings,
    log: ToolLog,
) -> list[Any]:
    """Four role agents. Intake and urgency look up phrases; routing searches guidelines."""
    from agent_framework import Agent, tool

    prompts = load_prompts()

    @tool
    def lookup_clinical_terms(symptoms: str) -> str:
        """Match symptom text to the demo clinical phrase list. Returns JSON."""
        result = safe_lookup(
            symptoms,
            history=list(request.history),
            age=request.age,
            gender=None if request.gender is None else request.gender.value,
        )
        if not result["ok"]:
            log.failures.append(str(result.get("error", "lookup failed")))
        return json.dumps(result)

    @tool
    def search_guidelines(query: str) -> str:
        """Search demo triage guideline snippets. Returns JSON."""
        result = query_guidelines(
            query,
            endpoint=settings.azure_search_endpoint,
            index=settings.azure_search_index,
        )
        if not result["ok"]:
            log.failures.append(str(result.get("error", "guideline search failed")))
        return json.dumps(result)

    return [
        Agent(
            client=client,
            name="intake",
            instructions=prompts["intake"],
            tools=[lookup_clinical_terms],
        ),
        Agent(
            client=client,
            name="urgency",
            instructions=prompts["urgency"],
            tools=[lookup_clinical_terms],
        ),
        Agent(
            client=client,
            name="routing",
            instructions=prompts["routing"],
            tools=[search_guidelines],
        ),
        Agent(
            client=client,
            name="safety_review",
            instructions=prompts["safety_review"],
        ),
    ]


def extract_agent_messages(result: Any) -> list[tuple[str, str]]:
    """Collect (author, text) pairs from a workflow run result."""
    if hasattr(result, "get_outputs"):
        outputs = list(result.get_outputs())
    elif isinstance(result, list):
        outputs = result
    else:
        outputs = [result]

    messages: list[tuple[str, str]] = []
    for output in outputs:
        msg_list = getattr(output, "messages", None)
        if msg_list is None and isinstance(output, list):
            msg_list = output
        if msg_list is None:
            text = getattr(output, "text", None)
            if text:
                author = getattr(output, "author_name", None) or "agent"
                messages.append((str(author), str(text)))
            continue
        for msg in msg_list:
            text = getattr(msg, "text", None) or ""
            if not text:
                contents = getattr(msg, "contents", None) or []
                text = " ".join(str(part) for part in contents if part)
            if not text:
                continue
            author = getattr(msg, "author_name", None) or getattr(msg, "role", None) or "agent"
            messages.append((str(author), str(text)))
    return messages


async def run_workflow(
    request: TriageRequest,
    settings: Settings,
    correlation_id: str,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Run intake, urgency, routing, and safety review against the Foundry model."""
    from agent_framework.orchestrations import SequentialBuilder

    log = ToolLog()
    client = build_client(settings)
    agents = build_agents(client, request, settings, log)
    workflow = SequentialBuilder(participants=agents, output_from="all").build()
    history = "; ".join(request.history) if request.history else "none"
    age = "unknown" if request.age is None else str(request.age)
    gender = "unknown" if request.gender is None else request.gender.value
    prompt = render_case(
        request.symptoms,
        age=age,
        gender=gender,
        channel=request.channel.value,
        history=history,
        correlation_id=correlation_id,
    )
    result = await workflow.run(prompt)
    return extract_agent_messages(result), list(log.failures)
