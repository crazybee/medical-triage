"""Configuration errors for the Foundry runtime.

Kept free of Azure SDK imports so local mode can surface a clear 503.
"""


class FoundryConfigError(RuntimeError):
    """Foundry mode was selected without the settings it needs."""
