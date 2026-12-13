"""Create or update the five Foundry prompt agents in an existing project.

Usage:
    python scripts/deploy_foundry.py --mcp-url https://host/mcp --mcp-token TOKEN

Reads FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_MODEL from the environment.
Specialists are published with the A2A protocol so the orchestrator can call
them as connected agents. The script then smoke-calls the orchestrator.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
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

MCP_CONNECTION = "triage-mcp"


def _mcp_tool(url: str, connection_id: str, allowed: tuple[str, ...]):
    from azure.ai.projects.models import MCPTool

    return MCPTool(
        server_label="triage-tools",
        server_url=url,
        project_connection_id=connection_id,
        allowed_tools=list(allowed),
        require_approval="never",
    )


def _put_connection(
    account: str,
    resource_group: str,
    project: str,
    name: str,
    properties: dict,
    secret: str = "",
) -> str:
    subscription = subprocess.check_output(
        ["az", "account", "show", "--query", "id", "-o", "tsv"],
        text=True,
    ).strip()
    arm_path = (
        f"/subscriptions/{subscription}/resourceGroups/{resource_group}"
        f"/providers/Microsoft.CognitiveServices/accounts/{account}"
        f"/projects/{project}/connections/{name}"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as handle:
        json.dump({"properties": properties}, handle)
        body_path = handle.name
    try:
        result = subprocess.run(
            [
                "az",
                "rest",
                "--method",
                "put",
                "--url",
                f"https://management.azure.com{arm_path}?api-version=2025-04-01-preview",
                "--body",
                f"@{body_path}",
                "--query",
                "name",
                "-o",
                "tsv",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
    finally:
        os.remove(body_path)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or f"{name} connection create failed")
        if secret:
            detail = detail.replace(secret, "***")
        raise SystemExit(detail)
    return name


def _ensure_mcp_connection(
    account: str,
    resource_group: str,
    project: str,
    url: str,
    token: str,
) -> str:
    """Store the MCP bearer token in a project connection.

    Foundry rejects Authorization headers on an agent definition. The connection
    holds the header and is referenced by name from the MCP tool.
    """
    return _put_connection(
        account,
        resource_group,
        project,
        MCP_CONNECTION,
        {
            "authType": "CustomKeys",
            "category": "RemoteTool",
            "target": url,
            "credentials": {"keys": {"Authorization": f"Bearer {token}"}},
            "metadata": {},
        },
        secret=token,
    )


def _ensure_a2a_connection(
    account: str,
    resource_group: str,
    project: str,
    endpoint: str,
    name: str,
) -> str:
    """Point the orchestrator at a specialist through the specialist's own identity."""
    connection = f"triage-a2a-{name}"
    return _put_connection(
        account,
        resource_group,
        project,
        connection,
        {
            "authType": "AgenticIdentityToken",
            "category": "RemoteA2A",
            "target": agent_endpoint(endpoint, name) + "/protocols/a2a",
            "audience": "https://ai.azure.com",
            "credentials": {},
            "metadata": {},
        },
    )


def _project_parts(endpoint: str) -> tuple[str, str]:
    trimmed = endpoint.rstrip("/")
    host, separator, path = trimmed.partition("/api/projects/")
    account = host.split("//", 1)[-1].split(".", 1)[0]
    project = path.split("/", 1)[0] if separator else ""
    if not account or not project:
        raise SystemExit("FOUNDRY_PROJECT_ENDPOINT must be a Foundry project URL")
    return account, project


def _a2a_tool(connection_name: str):
    from azure.ai.projects.models import A2ATool

    return A2ATool(a2a_version="1.0", project_connection_id=connection_name)


def _agent_card(name: str):
    from azure.ai.projects.models import AgentCard, AgentCardSkill

    return AgentCard(
        version="1.0",
        description=f"Demo triage {name} agent. Not a medical device.",
        skills=[
            AgentCardSkill(
                id=name,
                name=name,
                description=f"Run the {name} step of the triage pipeline.",
            )
        ],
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
        agent_card=_agent_card(name),
        agent_endpoint=AgentEndpointConfig(
            protocol_configuration=ProtocolConfiguration(
                responses=ResponsesProtocolConfiguration(),
                a2a=A2AProtocolConfiguration(),
            ),
            authorization_schemes=[EntraAuthorizationScheme()],
        ),
    )


def _agent_principal(client, name: str) -> str:
    from azure.core.rest import HttpRequest

    response = client.send_request(
        HttpRequest("GET", f"/agents/{name}", params={"api-version": "v1"})
    )
    if response.status_code >= 400:
        raise SystemExit(response.text())
    principal = json.loads(response.text()).get("instance_identity", {}).get("principal_id", "")
    if not principal:
        raise SystemExit(f"{name} has no identity to grant")
    return principal


def _assign_role(principal: str, role: str, scope: str) -> None:
    result = subprocess.run(
        [
            "az",
            "role",
            "assignment",
            "create",
            "--assignee-object-id",
            principal,
            "--assignee-principal-type",
            "ServicePrincipal",
            "--role",
            role,
            "--scope",
            scope,
            "--query",
            "id",
            "-o",
            "tsv",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 and "RoleAssignmentExists" not in (result.stderr or ""):
        raise SystemExit(result.stderr or result.stdout or f"could not grant {role}")


def _grant_orchestrator_access(client, account: str, resource_group: str, project: str) -> None:
    """Give each agent identity permission to run, and the orchestrator permission to call them.

    A missing role surfaces as a tool error, not an authorization error.
    """
    subscription = subprocess.check_output(
        ["az", "account", "show", "--query", "id", "-o", "tsv"],
        text=True,
    ).strip()
    account_scope = (
        f"/subscriptions/{subscription}/resourceGroups/{resource_group}"
        f"/providers/Microsoft.CognitiveServices/accounts/{account}"
    )
    agent_scope = f"{account_scope}/projects/{project}/agents"
    orchestrator = _agent_principal(client, ORCHESTRATOR)
    _assign_role(orchestrator, "Foundry User", account_scope)
    for name in specialist_names():
        _assign_role(_agent_principal(client, name), "Foundry User", account_scope)
        _assign_role(orchestrator, "Foundry Agent Consumer", f"{agent_scope}/{name}")
        print(f"granted {name}")


def deploy(
    endpoint: str,
    model: str,
    mcp_url: str,
    mcp_token: str,
    resource_group: str,
) -> None:
    """Upsert specialists, then the orchestrator that calls them."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    account, project = _project_parts(endpoint)
    connection = _ensure_mcp_connection(account, resource_group, project, mcp_url, mcp_token)
    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=endpoint, credential=credential, allow_preview=True)
    try:
        for spec in SPECIALISTS:
            name = str(spec["name"])
            raw_tools = spec["mcp_tools"]
            allowed = tuple(str(item) for item in raw_tools) if isinstance(raw_tools, tuple) else ()
            tools = [_mcp_tool(mcp_url, connection, allowed)] if allowed else []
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
            [
                _a2a_tool(
                    _ensure_a2a_connection(account, resource_group, project, endpoint, name)
                )
                for name in specialist_names()
            ],
        )
        print(f"updated {ORCHESTRATOR}")
        _grant_orchestrator_access(client, account, resource_group, project)
        _smoke(client)
    finally:
        client.close()


def _parse_model_findings(text: str):
    """Load the parser file directly so the deploy job does not import the app."""
    import importlib.util

    path = ROOT / "triage" / "foundry" / "parser.py"
    spec = importlib.util.spec_from_file_location("triage_foundry_parser", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"could not load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse_model_findings(text)


def _smoke(client) -> None:
    """Fail the release if the orchestrator does not return JSON.

    A role granted a moment earlier can take a short time to apply, so retry.
    """
    import time

    openai = client.get_openai_client(agent_name=ORCHESTRATOR)
    prompt = (
        "Patient age 30. History: none. Symptoms: sore throat and runny nose. "
        "Return the safety JSON only."
    )
    last_error = "orchestrator smoke call did not return urgency JSON"
    for attempt in range(1, 7):
        try:
            response = openai.responses.create(input=prompt)
        except Exception as exc:
            response_body = getattr(getattr(exc, "response", None), "text", None)
            last_error = response_body or str(exc)
            print(f"smoke attempt {attempt} failed")
            time.sleep(30)
            continue
        text = getattr(response, "output_text", None) or ""
        if _parse_model_findings(str(text)) is not None:
            print("smoke ok")
            return
        last_error = "orchestrator smoke call did not return urgency JSON"
        print(f"smoke attempt {attempt} returned no urgency JSON")
        time.sleep(30)
    raise SystemExit(last_error)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mcp-url", required=True)
    parser.add_argument("--mcp-token", default=os.environ.get("TRIAGE_MCP_TOKEN", ""))
    args = parser.parse_args()
    endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
    model = os.environ.get("FOUNDRY_MODEL", "").strip()
    resource_group = os.environ.get("FOUNDRY_RG", "").strip()
    if not endpoint or not model or not resource_group or not args.mcp_token:
        raise SystemExit(
            "FOUNDRY_PROJECT_ENDPOINT, FOUNDRY_MODEL, FOUNDRY_RG, and TRIAGE_MCP_TOKEN are required"
        )
    deploy(endpoint, model, args.mcp_url, args.mcp_token, resource_group)


if __name__ == "__main__":
    main()
