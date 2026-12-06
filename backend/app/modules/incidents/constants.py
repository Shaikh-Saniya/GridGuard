"""Layer 3 incident-management vocabulary and contract versions.

Layer 1 and Layer 2 keep their own vocabularies. Layer 1 is authoritative and is
never downgraded, delayed, suppressed or closed by Layer 3. This module defines
only constant names, allowed values and policy/contract versions used by the
Layer 3 persistence layer and, later, the Phase 4 decision engine.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Source layers and statuses
# ---------------------------------------------------------------------------
SOURCE_LAYER_LAYER1 = "LAYER1"
SOURCE_LAYER_LAYER2 = "LAYER2"
SOURCE_LAYERS = (SOURCE_LAYER_LAYER1, SOURCE_LAYER_LAYER2)

# Real Layer 1 alert statuses (there is no RECOVERING or HIGH in Layer 1).
LAYER1_STATUSES = ("ACTIVE", "STALE", "CLOSED")
LAYER1_SEVERITIES = ("WARNING", "CRITICAL")

# Layer 2 source-level states. Candidates remain source state and never create
# a unified incident on their own.
LAYER2_SOURCE_STATES = (
    "WARMING_UP",
    "NORMAL",
    "CANDIDATE",
    "CONFIRMED",
    "ACTIVE",
    "RECOVERING",
    "CLOSED",
    "UNRELIABLE",
    "UNAVAILABLE",
)

# Union persisted on source-event snapshots. Deduplicated in a stable order.
SOURCE_STATUSES = tuple(dict.fromkeys(LAYER1_STATUSES + LAYER2_SOURCE_STATES))

# ---------------------------------------------------------------------------
# Unified incident state and severity
# ---------------------------------------------------------------------------
# RECOVERING is a Layer 3 unified state; it is not a Layer 1 status.
UNIFIED_INCIDENT_STATUSES = ("ACTIVE", "RECOVERING", "STALE", "CLOSED")
UNIFIED_INCIDENT_SEVERITIES = ("WARNING", "CRITICAL")

# Data-quality status stays distinct from the incident lifecycle status. These
# values are never treated as NORMAL and telemetry gaps are never bridged.
DATA_QUALITY_NORMAL = "NORMAL"
DATA_QUALITY_STALE = "STALE"
DATA_QUALITY_UNRELIABLE = "UNRELIABLE"
DATA_QUALITY_UNAVAILABLE = "UNAVAILABLE"
DATA_QUALITY_STATUSES = (
    DATA_QUALITY_NORMAL,
    DATA_QUALITY_STALE,
    DATA_QUALITY_UNRELIABLE,
    DATA_QUALITY_UNAVAILABLE,
)

# Layer 1 authority vs the explicit Layer 3 presentation default used for a
# Layer 2-only confirmed event.
SEVERITY_ORIGIN_LAYER1_AUTHORITY = "LAYER1_AUTHORITY"
SEVERITY_ORIGIN_LAYER3_DEFAULT = "LAYER3_DEFAULT"
SEVERITY_ORIGINS = (
    SEVERITY_ORIGIN_LAYER1_AUTHORITY,
    SEVERITY_ORIGIN_LAYER3_DEFAULT,
)

# ---------------------------------------------------------------------------
# Contract / policy versions
# ---------------------------------------------------------------------------
SOURCE_EVENT_CONTRACT_VERSION = "layer3_source_event_v1"
INCIDENT_CONTRACT_VERSION = "layer3_incident_v1"
ASSOCIATION_POLICY_VERSION = "layer3_association_v1"

# Association policy: same device + same demo run + overlapping active-event
# intervals. Overlap alone is never sufficient; an explicit scenario or
# correlation rule must also support the association.
ASSOCIATION_REQUIRES_SAME_DEVICE = True
ASSOCIATION_REQUIRES_SAME_DEMO_RUN = True
ASSOCIATION_REQUIRES_OVERLAP = True
ASSOCIATION_REQUIRES_EXPLICIT_RULE = True

# Default association rule identifier recorded on links.
DEFAULT_ASSOCIATION_RULE = "same_device_same_run_overlapping_intervals"


def sql_in(values: tuple[str, ...]) -> str:
    """Return a comma-separated SQL literal list for a CHECK constraint."""

    return ", ".join("'" + value.replace("'", "''") + "'" for value in values)
