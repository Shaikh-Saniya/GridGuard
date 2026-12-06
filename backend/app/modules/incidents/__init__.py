"""Layer 3 unified incident management (persistence and contracts).

Phase 3 provides storage and contracts only. The decision engine that creates
and associates incidents is implemented in Phase 4.
"""

from app.modules.incidents.constants import (  # noqa: F401
    ASSOCIATION_POLICY_VERSION,
    INCIDENT_CONTRACT_VERSION,
    SOURCE_EVENT_CONTRACT_VERSION,
)

__all__ = [
    "ASSOCIATION_POLICY_VERSION",
    "INCIDENT_CONTRACT_VERSION",
    "SOURCE_EVENT_CONTRACT_VERSION",
]
