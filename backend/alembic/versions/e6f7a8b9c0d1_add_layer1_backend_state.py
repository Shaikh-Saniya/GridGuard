"""Persist Layer 1 state in the backend database and complete replay records."""

from alembic import op
import sqlalchemy as sa


revision = "e6f7a8b9c0d1"
down_revision = "c9e4a1b2d3f4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("replay_runs", sa.Column("processed_readings", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("replay_runs", sa.Column("valid_readings", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("replay_runs", sa.Column("invalid_readings", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("replay_runs", sa.Column("source_file", sa.String(), nullable=True))
    op.add_column("replay_runs", sa.Column("current_source_timestamp", sa.String(), nullable=True))
    op.add_column("replay_runs", sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("replay_runs", sa.Column("started_at", sa.DateTime(), nullable=True))
    op.add_column("replay_runs", sa.Column("paused_at", sa.DateTime(), nullable=True))
    op.add_column("replay_runs", sa.Column("completed_at", sa.DateTime(), nullable=True))
    op.add_column("replay_runs", sa.Column("error_code", sa.String(), nullable=True))

    op.add_column("replay_events", sa.Column("case_id", sa.String(), nullable=True))
    op.add_column("replay_events", sa.Column("device_id", sa.String(), nullable=True))
    op.add_column("replay_events", sa.Column("source_row_index", sa.Integer(), nullable=True))
    op.add_column("replay_events", sa.Column("processed_at", sa.DateTime(), nullable=True))
    op.add_column("replay_events", sa.Column("layer_source", sa.String(), nullable=True))
    op.add_column("replay_events", sa.Column("rule_id", sa.String(), nullable=True))
    op.add_column("replay_events", sa.Column("severity", sa.String(), nullable=True))

    op.create_table(
        "layer1_rule_states",
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("device_id", "rule_id"),
    )
    op.create_table(
        "layer1_alert_records",
        sa.Column("alert_id", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=False),
        sa.Column("alert", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("alert_id"),
    )
    op.create_index("ix_layer1_alert_records_device_id", "layer1_alert_records", ["device_id"])
    op.create_index("ix_layer1_alert_records_rule_id", "layer1_alert_records", ["rule_id"])
    op.create_table(
        "layer1_reading_identities",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("timestamp_utc", sa.String(), nullable=False),
        sa.Column("payload_hash", sa.String(), nullable=False),
        sa.Column("reading", sa.JSON(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "timestamp_utc", name="uq_layer1_reading_identity"),
    )
    op.create_index("ix_layer1_reading_identities_device_id", "layer1_reading_identities", ["device_id"])
    op.create_table(
        "layer1_configuration_records",
        sa.Column("configuration_version", sa.String(), nullable=False),
        sa.Column("configuration_hash", sa.String(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("configuration_version"),
    )


def downgrade() -> None:
    op.drop_table("layer1_configuration_records")
    op.drop_index("ix_layer1_reading_identities_device_id", table_name="layer1_reading_identities")
    op.drop_table("layer1_reading_identities")
    op.drop_index("ix_layer1_alert_records_rule_id", table_name="layer1_alert_records")
    op.drop_index("ix_layer1_alert_records_device_id", table_name="layer1_alert_records")
    op.drop_table("layer1_alert_records")
    op.drop_table("layer1_rule_states")
    for column in ("severity", "rule_id", "layer_source", "processed_at", "source_row_index", "device_id", "case_id"):
        op.drop_column("replay_events", column)
    for column in (
        "error_code",
        "completed_at",
        "paused_at",
        "started_at",
        "attempt",
        "current_source_timestamp",
        "source_file",
        "invalid_readings",
        "valid_readings",
        "processed_readings",
    ):
        op.drop_column("replay_runs", column)
