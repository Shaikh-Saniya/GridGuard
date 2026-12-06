"""Add Layer 3 unified incident tables.

Revision ID: c3d4e5f6a7b8
Revises: b7c1d2e3f4a5
Create Date: 2026-12-06

Adds isolated Layer 3 persistence:
* layer_source_events (normalized source-event/state snapshots)
* unified_incidents
* incident_source_links (idempotent source -> incident mapping)
* incident_severity_history (append-only)
* incident_event_history (append-only)
* incident_critical_episodes (idempotent unified critical-episode tracking)

No legacy ``alerts``/``anomaly_results`` tables are reused and there are no
cross-database foreign keys.
"""

from alembic import op
import sqlalchemy as sa


revision = "c3d4e5f6a7b8"
down_revision = "b7c1d2e3f4a5"
branch_labels = None
depends_on = None


SOURCE_STATUSES = (
    "'ACTIVE','STALE','CLOSED','WARMING_UP','NORMAL','CANDIDATE',"
    "'CONFIRMED','RECOVERING','UNRELIABLE','UNAVAILABLE'"
)
SEVERITIES = "'WARNING','CRITICAL'"
SEVERITY_ORIGINS = "'LAYER1_AUTHORITY','LAYER3_DEFAULT'"
UNIFIED_STATUSES = "'ACTIVE','RECOVERING','STALE','CLOSED'"


def upgrade() -> None:
    op.create_table(
        "layer_source_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("source_fingerprint", sa.String(), nullable=False),
        sa.Column("demo_run_id", sa.String(), nullable=True),
        sa.Column("source_layer", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("source_event_id", sa.String(), nullable=True),
        sa.Column("event_start_at_utc", sa.DateTime(), nullable=True),
        sa.Column("is_confirmed_event", sa.Boolean(), nullable=False),
        sa.Column("source_status", sa.String(), nullable=False),
        sa.Column("source_severity", sa.String(), nullable=True),
        sa.Column("severity_origin", sa.String(), nullable=True),
        sa.Column("confirmed_at_utc", sa.DateTime(), nullable=True),
        sa.Column("event_end_at_utc", sa.DateTime(), nullable=True),
        sa.Column("close_reason", sa.String(), nullable=True),
        sa.Column("original_start_timestamp_text", sa.String(), nullable=True),
        sa.Column("original_timezone_name", sa.String(), nullable=True),
        sa.Column("snapshot_at_utc", sa.DateTime(), nullable=False),
        sa.Column("first_seen_at_utc", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at_utc", sa.DateTime(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("contract_version", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "source_layer IN ('LAYER1','LAYER2')",
            name="ck_layer_source_event_layer",
        ),
        sa.CheckConstraint(
            f"source_status IN ({SOURCE_STATUSES})",
            name="ck_layer_source_event_status",
        ),
        sa.CheckConstraint(
            f"source_severity IS NULL OR source_severity IN ({SEVERITIES})",
            name="ck_layer_source_event_severity",
        ),
        sa.CheckConstraint(
            f"severity_origin IS NULL OR severity_origin IN ({SEVERITY_ORIGINS})",
            name="ck_layer_source_event_severity_origin",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_fingerprint"),
    )
    op.create_index(
        "ix_layer_source_events_device_layer_status",
        "layer_source_events",
        ["device_id", "source_layer", "source_status"],
    )
    op.create_index(
        "ix_layer_source_events_demo_run",
        "layer_source_events",
        ["demo_run_id"],
    )
    op.create_index(
        "ix_layer_source_events_event",
        "layer_source_events",
        ["source_layer", "device_id", "source_event_id", "event_start_at_utc"],
    )

    op.create_table(
        "unified_incidents",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_key", sa.String(), nullable=False),
        sa.Column("demo_run_id", sa.String(), nullable=True),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("severity_origin", sa.String(), nullable=False),
        sa.Column("max_severity", sa.String(), nullable=False),
        sa.Column("critical_episode_count", sa.Integer(), nullable=False),
        sa.Column("primary_source_layer", sa.String(), nullable=True),
        sa.Column("association_policy_version", sa.String(), nullable=False),
        sa.Column(
            "data_quality_status",
            sa.String(),
            nullable=False,
            server_default="NORMAL",
        ),
        sa.Column("data_quality_reason", sa.String(), nullable=True),
        sa.Column("first_detected_at_utc", sa.DateTime(), nullable=False),
        sa.Column("last_updated_at_utc", sa.DateTime(), nullable=False),
        sa.Column("closed_at_utc", sa.DateTime(), nullable=True),
        sa.Column("close_reason", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            f"status IN ({UNIFIED_STATUSES})",
            name="ck_unified_incident_status",
        ),
        sa.CheckConstraint(
            f"severity IN ({SEVERITIES})",
            name="ck_unified_incident_severity",
        ),
        sa.CheckConstraint(
            f"max_severity IN ({SEVERITIES})",
            name="ck_unified_incident_max_severity",
        ),
        sa.CheckConstraint(
            f"severity_origin IN ({SEVERITY_ORIGINS})",
            name="ck_unified_incident_severity_origin",
        ),
        sa.CheckConstraint(
            f"primary_source_layer IS NULL OR primary_source_layer IN ('LAYER1','LAYER2')",
            name="ck_unified_incident_primary_layer",
        ),
        sa.CheckConstraint(
            "data_quality_status IN ('NORMAL','STALE','UNRELIABLE','UNAVAILABLE')",
            name="ck_unified_incident_data_quality",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_key"),
    )
    op.create_index(
        "ix_unified_incidents_device_status",
        "unified_incidents",
        ["device_id", "status"],
    )
    op.create_index(
        "ix_unified_incidents_demo_run",
        "unified_incidents",
        ["demo_run_id"],
    )

    op.create_table(
        "incident_source_links",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("source_event_row_id", sa.String(), nullable=False),
        sa.Column("association_rule", sa.String(), nullable=False),
        sa.Column("linked_at_utc", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["unified_incidents.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_event_row_id"], ["layer_source_events.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_event_row_id", name="uq_incident_source_event"
        ),
        sa.UniqueConstraint(
            "incident_id",
            "source_event_row_id",
            name="uq_incident_source_pair",
        ),
    )
    op.create_index(
        "ix_incident_source_links_incident",
        "incident_source_links",
        ["incident_id"],
    )

    op.create_table(
        "incident_severity_history",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("severity_origin", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("changed_at_utc", sa.DateTime(), nullable=False),
        sa.Column("history_fingerprint", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            f"severity IN ({SEVERITIES})",
            name="ck_incident_severity_history_severity",
        ),
        sa.CheckConstraint(
            f"severity_origin IN ({SEVERITY_ORIGINS})",
            name="ck_incident_severity_history_origin",
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["unified_incidents.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("history_fingerprint"),
    )
    op.create_index(
        "ix_incident_severity_history_incident_changed",
        "incident_severity_history",
        ["incident_id", "changed_at_utc"],
    )

    op.create_table(
        "incident_event_history",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("from_status", sa.String(), nullable=True),
        sa.Column("to_status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("occurred_at_utc", sa.DateTime(), nullable=False),
        sa.Column("history_fingerprint", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            f"from_status IS NULL OR from_status IN ({UNIFIED_STATUSES})",
            name="ck_incident_event_history_from_status",
        ),
        sa.CheckConstraint(
            f"to_status IN ({UNIFIED_STATUSES})",
            name="ck_incident_event_history_to_status",
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["unified_incidents.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("history_fingerprint"),
    )
    op.create_index(
        "ix_incident_event_history_incident_occurred",
        "incident_event_history",
        ["incident_id", "occurred_at_utc"],
    )

    op.create_table(
        "incident_critical_episodes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("episode_index", sa.Integer(), nullable=False),
        sa.Column("entered_at_utc", sa.DateTime(), nullable=False),
        sa.Column("exited_at_utc", sa.DateTime(), nullable=True),
        sa.Column("trigger_source_event_id", sa.String(), nullable=True),
        sa.Column("episode_fingerprint", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["incident_id"], ["unified_incidents.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "incident_id",
            "episode_index",
            name="uq_incident_critical_episode_index",
        ),
        sa.UniqueConstraint("episode_fingerprint"),
    )
    op.create_index(
        "ix_incident_critical_episodes_incident",
        "incident_critical_episodes",
        ["incident_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_incident_critical_episodes_incident",
        table_name="incident_critical_episodes",
    )
    op.drop_table("incident_critical_episodes")

    op.drop_index(
        "ix_incident_event_history_incident_occurred",
        table_name="incident_event_history",
    )
    op.drop_table("incident_event_history")

    op.drop_index(
        "ix_incident_severity_history_incident_changed",
        table_name="incident_severity_history",
    )
    op.drop_table("incident_severity_history")

    op.drop_index(
        "ix_incident_source_links_incident",
        table_name="incident_source_links",
    )
    op.drop_table("incident_source_links")

    op.drop_index("ix_unified_incidents_demo_run", table_name="unified_incidents")
    op.drop_index(
        "ix_unified_incidents_device_status", table_name="unified_incidents"
    )
    op.drop_table("unified_incidents")

    op.drop_index(
        "ix_layer_source_events_event", table_name="layer_source_events"
    )
    op.drop_index(
        "ix_layer_source_events_demo_run", table_name="layer_source_events"
    )
    op.drop_index(
        "ix_layer_source_events_device_layer_status",
        table_name="layer_source_events",
    )
    op.drop_table("layer_source_events")
