"""Export Agent Framework traces when Application Insights is configured."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_configured = False


def configure_tracing(connection_string: str) -> str | None:
    """Turn on Azure Monitor export once per process.

    Returns an error note when setup fails. An empty connection string does nothing.
    """
    global _configured
    if not connection_string or _configured:
        return None
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor

        configure_azure_monitor(connection_string=connection_string)
    except Exception as exc:
        logger.warning("application insights export was not enabled: %s", exc)
        return f"tracing export unavailable: {exc}"
    _configured = True
    return None
