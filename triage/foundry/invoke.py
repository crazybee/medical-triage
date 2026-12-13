"""Call the Foundry orchestrator agent. Specialists run inside the project."""

from __future__ import annotations

from typing import Any

from ..config import Settings
from ..models import TriageRequest
from .prompts import render_case


def extract_response_text(response: Any) -> str:
    """Pull assistant text from an OpenAI responses payload."""
    direct = getattr(response, "output_text", None)
    if isinstance(direct, str) and direct.strip():
        return direct
    chunks: list[str] = []
    for item in getattr(response, "output", None) or []:
        for part in getattr(item, "content", None) or []:
            text = getattr(part, "text", None)
            if text:
                chunks.append(str(text))
    return "\n".join(chunks)


def invoke_orchestrator(settings: Settings, request: TriageRequest, correlation_id: str) -> str:
    """Send one encounter to the orchestrator and return its text."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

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
    client = AIProjectClient(
        endpoint=settings.foundry_project_endpoint,
        credential=DefaultAzureCredential(),
        allow_preview=True,
    )
    try:
        openai = client.get_openai_client(agent_name=settings.foundry_agent_name)
        response = openai.responses.create(input=prompt)
    finally:
        client.close()
    return extract_response_text(response)
