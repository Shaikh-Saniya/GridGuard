"""Layer 3 unified incident management (persistence, contracts, decisions).

Phase 3 provides storage and contracts; Phase 4 adds the decision engine that
turns normalized source events into unified incidents.
"""

from app.modules.incidents.constants import (  # noqa: F401
    ASSOCIATION_POLICY_VERSION,
    INCIDENT_CONTRACT_VERSION,
    SOURCE_EVENT_CONTRACT_VERSION,
)
from app.modules.incidents.engine import Layer3DecisionEngine, IngestResult  # noqa: F401
from app.modules.incidents.schemas import (  # noqa: F401
    DedupeResult,
    IncidentDetailOut,
    IncidentSourceOut,
    SourceEventSnapshotIn,
    SourceEventSnapshotOut,
    SeverityHistoryOut,
    UnifiedIncidentOut,
)

__all__ = [
    "ASSOCIATION_POLICY_VERSION",
    "INCIDENT_CONTRACT_VERSION",
    "SOURCE_EVENT_CONTRACT_VERSION",
    "Layer3DecisionEngine",
    "IngestResult",
    "SourceEventSnapshotIn",
    "SourceEventSnapshotOut",
    "SeverityHistoryOut",
    "UnifiedIncidentOut",
    "IncidentDetailOut",
    "IncidentSourceOut",
    "DedupeResult",
]
