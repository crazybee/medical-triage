"""Optional input screen before a model call.

Clinical self-harm wording is a triage signal, so this shield looks for prompt
attacks rather than blocking those phrases. The rule overlay still runs when
the shield stops the model.
"""

from __future__ import annotations


def screen_text(text: str, endpoint: str, *, subject: str) -> str | None:
    """Return a block reason, or ``None`` when the text may be trusted.

    An empty endpoint skips the check and does not import the Content Safety SDK.
    Clinical self-harm wording is not what this shield blocks.
    """
    if not endpoint or not str(text).strip():
        return None

    from azure.ai.contentsafety import ContentSafetyClient
    from azure.ai.contentsafety.models import ShieldPromptOptions
    from azure.identity import DefaultAzureCredential

    client = ContentSafetyClient(endpoint, DefaultAzureCredential())
    result = client.shield_prompt(ShieldPromptOptions(user_prompt=text))
    analysis = getattr(result, "user_prompt_analysis", None)
    if analysis is not None and getattr(analysis, "attack_detected", False):
        return f"prompt injection detected in {subject}"
    return None


def screen_symptoms(text: str, endpoint: str) -> str | None:
    """Screen the patient text before it is sent to the orchestrator."""
    return screen_text(text, endpoint, subject="symptom text")


def screen_output(text: str, endpoint: str) -> str | None:
    """Screen the orchestrator's patient-facing answer before it is returned."""
    return screen_text(text, endpoint, subject="model output")
