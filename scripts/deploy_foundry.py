"""Create or update the five Foundry prompt agents in an existing project.

Usage:
    python scripts/deploy_foundry.py --mcp-url https://host/mcp --mcp-token TOKEN

Reads FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_MODEL from the environment.
Specialists are published with the A2A protocol so the orchestrator can call
them as connected agents. The script then smoke-calls the orchestrator.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents.catalog import (  # noqa: E402
    ORCHESTRATOR,
    SPECIALISTS,
    agent_endpoint,
    load_instructions,
    specialist_names,
)


def _mcp_tool(url: str, token: str, allowed: tuple[str, ...]):
    from azure.ai.projects.models import MCPTool

    return MCPTool(
        server_label="triage-tools",
        server_url=url,
        headers={"Authorization": f"Bearer {token}"},
        allowed_tools=list(allowed),
        require_approval="never",
    )


def _a2a_tool(project_endpoint: str, name: str):
    from azure.ai.projects.models import A2ATool

    return A2ATool(
        base_url=agent_endpoint(project_endpoint, name),
        a2a_version="1.0",
        send_credentials_for_agent_card=True,
    )


def _publish(client, name: str, instructions: str, model: str, tools: list) -> None:
    from azure.ai.projects.models import (
        A2AProtocolConfiguration,
        AgentEndpointConfig,
        EntraAuthorizationScheme,
        PromptAgentDefinition,
        ProtocolConfiguration,
        ResponsesProtocolConfiguration,
    )

    client.agents.create_version(
        name,
        definition=PromptAgentDefinition(
            model=model,
            instructions=instructions,
            tools=tools or None,
        ),
        description="Demo triage agent. Not a medical device.",
    )
    client.agents.update_details(
        name,
        agent_endpoint=AgentEndpointConfig(
            protocol_configuration=ProtocolConfiguration(
                responses=ResponsesProtocolConfiguration(),
                a2a=A2AProtocolConfiguration(),
            ),
            authorization_schemes=[EntraAuthorizationScheme()],
        ),
    )


def deploy(endpoint: str, model: str, mcp_url: str, mcp_token: str) -> None:
    """Upsert specialists, then the orchestrator that calls them."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=endpoint, credential=credential, allow_preview=True)
    try:
        for spec in SPECIALISTS:
            name = str(spec["name"])
            raw_tools = spec["mcp_tools"]
            allowed = tuple(str(item) for item in raw_tools) if isinstance(raw_tools, tuple) else ()
            tools = [_mcp_tool(mcp_url, mcp_token, allowed)] if allowed else []
            _publish(
                client,
                name,
                load_instructions(str(spec["file"])),
                model,
                tools,
            )
            print(f"updated {name}")

        _publish(
            client,
            ORCHESTRATOR,
            load_instructions("orchestrator.md"),
            model,
            [_a2a_tool(endpoint, name) for name in specialist_names()],
        )
        print(f"updated {ORCHESTRATOR}")
        _smoke(client)
    finally:
        client.close()


def _smoke(client) -> None:
    """Fail the release if the orchestrator does not return JSON."""
    from triage.foundry.parser import parse_model_findings

    openai = client.get_openai_client(agent_name=ORCHESTRATOR)
    response = openai.responses.create(
        input=(
            "Patient age 30. History: none. Symptoms: sore throat and runny nose. "
            "Return the safety JSON only."
        )
    )
    text = getattr(response, "output_text", None) or ""
    if parse_model_findings(str(text)) is None:
        raise SystemExit("orchestrator smoke call did not return urgency JSON")
    print("smoke ok")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mcp-url", required=True)
    parser.add_argument("--mcp-token", default=os.environ.get("TRIAGE_MCP_TOKEN", ""))
    args = parser.parse_args()
    endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
    model = os.environ.get("FOUNDRY_MODEL", "").strip()
    if not endpoint or not model or not args.mcp_token:
        raise SystemExit(
            "FOUNDRY_PROJECT_ENDPOINT, FOUNDRY_MODEL, and TRIAGE_MCP_TOKEN are required"
        )
    deploy(endpoint, model, args.mcp_url, args.mcp_token)


if __name__ == "__main__":
    main()
