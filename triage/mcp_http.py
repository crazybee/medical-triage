"""HTTPS MCP endpoint the Foundry agents call for phrase lookup and guidelines."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Header, HTTPException

from .config import get_settings
from .foundry.tools import query_guidelines, safe_lookup

router = APIRouter(tags=["mcp"])

_TOOLS: list[dict[str, Any]] = [
    {
        "name": "lookup_clinical_terms",
        "description": (
            "Match symptom text to the demo clinical phrase list. "
            "Pass age and gender when known so intake can record them. Returns JSON."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "symptoms": {"type": "string"},
                "age": {"type": "integer"},
                "gender": {
                    "type": "string",
                    "enum": ["female", "male", "other", "unknown"],
                },
            },
            "required": ["symptoms"],
        },
    },
    {
        "name": "search_guidelines",
        "description": "Search demo triage guideline snippets. Returns JSON.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
]


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run one MCP tool and return an MCP tools/call result."""
    try:
        if name == "lookup_clinical_terms":
            raw_age = arguments.get("age")
            age = None if raw_age is None or raw_age == "" else int(raw_age)
            raw_gender = arguments.get("gender")
            gender = None if raw_gender is None or raw_gender == "" else str(raw_gender)
            payload = safe_lookup(
                str(arguments.get("symptoms", "")),
                age=age,
                gender=gender,
            )
        elif name == "search_guidelines":
            payload = query_guidelines(str(arguments.get("query", "")))
        else:
            raise ValueError(f"unknown tool {name}")
        return {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "isError": not bool(payload.get("ok", True)),
        }
    except Exception as exc:
        return {
            "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)})}],
            "isError": True,
        }


def handle_mcp_message(message: dict[str, Any]) -> dict[str, Any] | None:
    """Answer one JSON-RPC MCP message. Notifications (no id) return None."""
    msg_id = message.get("id")
    if msg_id is None:
        return None
    method = str(message.get("method", ""))
    params = message.get("params") or {}
    if method == "initialize":
        result: Any = {
            "protocolVersion": "2025-03-26",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "triage-tools", "version": "0.1.0"},
        }
    elif method == "tools/list":
        result = {"tools": _TOOLS}
    elif method == "tools/call":
        result = call_tool(str(params.get("name", "")), dict(params.get("arguments") or {}))
    else:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"method not found: {method}"},
        }
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _require_bearer(authorization: str | None) -> None:
    token = get_settings().mcp_token
    if not token or authorization != f"Bearer {token}":
        raise HTTPException(status_code=401, detail="MCP bearer token required")


@router.post("/mcp")
def mcp_post(
    body: dict[str, Any] | list[dict[str, Any]],
    authorization: str | None = Header(default=None),
) -> dict[str, Any] | list[Any] | None:
    """Streamable-HTTP style JSON response for one MCP request."""
    _require_bearer(authorization)
    if isinstance(body, list):
        replies = []
        for item in body:
            reply = handle_mcp_message(item)
            if reply is not None:
                replies.append(reply)
        return replies
    return handle_mcp_message(body)
