"""Adapter registry. TREG is a PENDING adapter: its identity and interface are unknown, so nothing is installed or guessed.
It becomes available only when the user supplies its exact name, source and interface (see docs/MILESTONE5_PLAN.md)."""
from __future__ import annotations

PENDING_ADAPTERS = {
    "treg": {"status": "pending", "reason": "TREG's identity and interface are unknown. ATLAS does not guess it and does not install "
             "similarly named packages. Supply its exact name, official source and interface to enable it."},
}


def listing() -> dict:
    from ..discovery.sources import SOURCES
    return {"available": sorted(SOURCES), "pending": PENDING_ADAPTERS}
