"""Runtime configuration read from environment variables / ``.env``.

Kept dependency-free (no pydantic-settings) so the service stays easy to install.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


_RUNTIMES = {"local", "foundry"}


def _require_runtime(name: str) -> str:
    runtime = name.strip().lower()
    if runtime not in _RUNTIMES:
        allowed = ", ".join(sorted(_RUNTIMES))
        raise ValueError(f"TRIAGE_RUNTIME must be one of: {allowed}")
    return runtime


@dataclass(frozen=True)
class Settings:
    """Process settings for the local rule pipeline and the Foundry runtime."""

    app_name: str = "multi-agent-triage"
    log_level: str = "INFO"
    min_confidence: float = 0.6
    require_human_for_emergency: bool = True
    runtime: str = "local"
    foundry_project_endpoint: str = ""
    foundry_model: str = ""
    foundry_agent_name: str = "triage-orchestrator"
    mcp_token: str = ""
    azure_search_endpoint: str = ""
    azure_search_index: str = "triage-guidelines"
    content_safety_endpoint: str = ""
    applicationinsights_connection_string: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_name=os.getenv("TRIAGE_APP_NAME", cls.app_name),
            log_level=os.getenv("TRIAGE_LOG_LEVEL", cls.log_level).upper(),
            min_confidence=_get_float("TRIAGE_MIN_CONFIDENCE", cls.min_confidence),
            require_human_for_emergency=_get_bool(
                "TRIAGE_REQUIRE_HUMAN_FOR_EMERGENCY",
                cls.require_human_for_emergency,
            ),
            runtime=_require_runtime(os.getenv("TRIAGE_RUNTIME", cls.runtime)),
            foundry_project_endpoint=os.getenv("FOUNDRY_PROJECT_ENDPOINT", "").strip(),
            foundry_model=os.getenv("FOUNDRY_MODEL", "").strip(),
            foundry_agent_name=os.getenv("FOUNDRY_AGENT_NAME", cls.foundry_agent_name).strip(),
            mcp_token=os.getenv("TRIAGE_MCP_TOKEN", "").strip(),
            azure_search_endpoint=os.getenv("AZURE_SEARCH_ENDPOINT", "").strip(),
            azure_search_index=os.getenv("AZURE_SEARCH_INDEX", cls.azure_search_index).strip(),
            content_safety_endpoint=os.getenv("CONTENT_SAFETY_ENDPOINT", "").strip(),
            applicationinsights_connection_string=os.getenv(
                "APPLICATIONINSIGHTS_CONNECTION_STRING", ""
            ).strip(),
        )


@lru_cache
def get_settings() -> Settings:
    """Cached process-wide settings."""
    return Settings.from_env()
