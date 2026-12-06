"""Layer 1 rule engine (independently importable, no Layer 2/3 dependencies)."""

from __future__ import annotations

from .safety_engine import SafetyEngine

__all__ = ["SafetyEngine"]
