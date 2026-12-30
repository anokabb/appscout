from __future__ import annotations

from .base import Provider
from .apple import AppleProvider


def get_provider(name: str, delay: float = 0.4) -> Provider:
    """Register new providers here (e.g. an Appfigures class that implements fetch_estimates)."""
    if name == "apple":
        return AppleProvider(delay=delay)
    raise ValueError("unknown provider %r" % name)
