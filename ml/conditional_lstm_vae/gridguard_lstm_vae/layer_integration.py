"""Layer 1 / Layer 2 integration rules (Phase 3 §3.11).

Mandatory rules implemented here:

1. Layer 1 runs independently of Layer 2.
2. Layer 2 never suppresses a Layer 1 alarm.
3. Layer 2 never delays a Layer 1 alarm.
4. Layer 2 never replaces a Layer 1 rule.
5. A Layer 2 anomaly event may create an *additional* anomaly warning.
6. The original source of every alarm is preserved.
7. Rule-based alarms and model-based anomaly events stay distinguishable.

The combine function is intentionally side-effect-free: Layer 1 records pass
through untouched; there is no code path that can drop, delay or replace a
Layer 1 alarm. The combined status is one of ``layer1_only``, ``layer2_only``,
``both``, ``neither``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def combined_status(layer1_active: bool, layer2_active: bool) -> str:
    if layer1_active and layer2_active:
        return "both"
    if layer1_active:
        return "layer1_only"
    if layer2_active:
        return "layer2_only"
    return "neither"


def combine_layer_outputs(
    layer1_alarms: list[dict[str, Any]],
    layer2_events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Combine independent layer outputs without altering Layer 1.

    ``layer1_alarms`` entries must carry at least a ``timestamp``; they are
    returned unchanged except for pass-through annotation fields that make the
    no-suppression/no-delay guarantee explicit and auditable.
    """

    l1_out: list[dict[str, Any]] = []
    for alarm in layer1_alarms:
        record = dict(alarm)
        record["source"] = "layer1"
        record["suppressed_by_layer2"] = False
        record["delayed_by_layer2"] = False
        record["delivered_at"] = record.get("timestamp")
        l1_out.append(record)

    l2_out: list[dict[str, Any]] = []
    for event in layer2_events:
        record = dict(event)
        record["source"] = "layer2"
        record["creates_additional_warning"] = True
        l2_out.append(record)

    return {
        "layer1_alarms": l1_out,
        "layer2_events": l2_out,
        "layer1_alarm_count": len(l1_out),
        "layer2_event_count": len(l2_out),
        "rules": [
            "Layer 1 runs independently of Layer 2.",
            "Layer 2 never suppresses, delays or replaces a Layer 1 alarm.",
            "A Layer 2 anomaly event is an additional warning only.",
            "Alarm sources are preserved and distinguishable.",
        ],
    }


def status_timeline(
    timestamps: list[datetime],
    layer1_alarm_timestamps: set[datetime],
    layer2_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Per-endpoint combined status, keeping the two layers separate."""

    def layer2_active(timestamp: datetime) -> bool:
        for event in layer2_events:
            start = event.get("event_start_timestamp")
            end = event.get("event_end_timestamp")
            if isinstance(start, str):
                start = datetime.fromisoformat(start)
            if isinstance(end, str):
                end = datetime.fromisoformat(end)
            if start is not None and end is not None and start <= timestamp <= end:
                return True
        return False

    timeline: list[dict[str, Any]] = []
    for timestamp in timestamps:
        l1 = timestamp in layer1_alarm_timestamps
        l2 = layer2_active(timestamp)
        timeline.append(
            {
                "timestamp": timestamp.isoformat(),
                "layer1_alarm": l1,
                "layer2_anomaly": l2,
                "combined_status": combined_status(l1, l2),
            }
        )
    return timeline
