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


@dataclass(frozen=True)
class Settings:
    """Values the safety review uses to decide when a human is needed."""

    app_name: str = "multi-agent-triage"
    log_level: str = "INFO"
    min_confidence: float = 0.6
    require_human_for_emergency: bool = True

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
        )


@lru_cache
def get_settings() -> Settings:
    """Cached process-wide settings."""
    return Settings.from_env()
