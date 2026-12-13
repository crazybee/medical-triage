"""Pull a structured findings object out of model text."""

from __future__ import annotations

import json
from typing import Any


def parse_model_findings(text: str) -> dict[str, Any] | None:
    """Return the last JSON object that includes an ``urgency`` field.

    Model prose and markdown fences are ignored. Text that never yields that
    object is a parse failure, not a disposition.
    """
    if not text or not text.strip():
        return None

    decoder = json.JSONDecoder()
    found: dict[str, Any] | None = None
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "urgency" in obj:
            found = obj
    return found


def findings_from_messages(messages: list[tuple[str, str]]) -> dict[str, Any] | None:
    """Use the latest agent message that contains a usable findings object."""
    for _author, text in reversed(messages):
        parsed = parse_model_findings(text)
        if parsed is not None:
            return parsed
    return None
