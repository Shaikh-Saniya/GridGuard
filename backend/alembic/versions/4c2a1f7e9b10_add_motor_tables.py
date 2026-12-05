"""Add motor predictive-maintenance tables.

Revision ID: 4c2a1f7e9b10
Revises: faea4dc1dd55
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "4c2a1f7e9b10"
down_revision = "faea4dc1dd55"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "motor_readings",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("t_amb", sa.Float(), nullable=True),
        sa.Column("humidity", sa.Float(), nullable=True),
        sa.Column("t_motor", sa.Float(), nullable=True),
        sa.Column("current_mA", sa.Float(), nullable=True),
        sa.Column("voltage_V", sa.Float(), nullable=True),
        sa.Column("power_W", sa.Float(), nullable=True),
        sa.Column("vibration_count", sa.Integer(), nullable=True),
        sa.Column("pwm_setting", sa.Integer(), nullable=True),
        sa.Column("motor_state", sa.String(), nullable=True),
        sa.Column("sensor_ok", sa.Boolean(), nullable=False),
        sa.Column("reason_code", sa.String(), nullable=True),
        sa.Column("validity_status", sa.JSON(), nullable=True),
        sa.Column("raw_value", sa.JSON(), nullable=True),
        sa.Column("label", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_reading_source"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_motor_readings_motor_source_ts", "motor_readings", ["motor_id", "source", "ts"])
    op.create_index("ix_motor_readings_run_ts", "motor_readings", ["run_id", "ts"])

    op.create_table(
        "motor_runs",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("original_run_id", sa.String(), nullable=True),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("scenario", sa.String(), nullable=True),
        sa.Column("speed_multiplier", sa.Float(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("baseline_snapshot", sa.JSON(), nullable=True),
        sa.Column("runtime_state_snapshot", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_run_source"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
    )

    op.create_table(
        "motor_features",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("t_amb", sa.Float(), nullable=True),
        sa.Column("t_motor", sa.Float(), nullable=True),
        sa.Column("humidity", sa.Float(), nullable=True),
        sa.Column("current_mA", sa.Float(), nullable=True),
        sa.Column("voltage_V", sa.Float(), nullable=True),
        sa.Column("power_W", sa.Float(), nullable=True),
        sa.Column("power_source", sa.String(), nullable=True),
        sa.Column("vibration_rate_per_min", sa.Float(), nullable=True),
        sa.Column("delta_t", sa.Float(), nullable=True),
        sa.Column("rise_rate_c_per_min", sa.Float(), nullable=True),
        sa.Column("tau_s", sa.Float(), nullable=True),
        sa.Column("cycle_count_abnormal", sa.Float(), nullable=True),
        sa.Column("degree_minutes_window", sa.Float(), nullable=False),
        sa.Column("degree_minutes_lifetime", sa.Float(), nullable=False),
        sa.Column("expected_temp_C", sa.Float(), nullable=True),
        sa.Column("residual_K", sa.Float(), nullable=True),
        sa.Column("ewma_residual_K", sa.Float(), nullable=True),
        sa.Column("cusum_pos", sa.Float(), nullable=True),
        sa.Column("cusum_neg", sa.Float(), nullable=True),
        sa.Column("cold_start", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_feature_source"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_motor_features_motor_source_ts", "motor_features", ["motor_id", "source", "ts"])

    op.create_table(
        "motor_rule_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("level", sa.String(), nullable=True),
        sa.Column("value", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("reason_code", sa.String(), nullable=False),
        sa.Column("requires", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_rule_event_source"),
        sa.CheckConstraint("rule_id IN ('R1','R2','R3','R4','R5','R6','R7')", name="ck_motor_rule_id"),
        sa.CheckConstraint("level IS NULL OR level IN ('Normal','Warning','Critical')", name="ck_motor_rule_level"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_motor_rule_events_motor_source_rule_ts", "motor_rule_events", ["motor_id", "source", "rule_id", "ts"])

    op.create_table(
        "motor_baselines",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("metric", sa.String(), nullable=False),
        sa.Column("mean", sa.Float(), nullable=True),
        sa.Column("std", sa.Float(), nullable=True),
        sa.Column("min", sa.Float(), nullable=True),
        sa.Column("max", sa.Float(), nullable=True),
        sa.Column("p50", sa.Float(), nullable=True),
        sa.Column("p95", sa.Float(), nullable=True),
        sa.Column("sample_count", sa.Float(), nullable=False),
        sa.Column("seeded", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_baseline_source"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("motor_id", "source", "metric", name="uq_motor_baseline_source_metric"),
    )

    op.create_table(
        "motor_state_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("from_state", sa.String(), nullable=False),
        sa.Column("to_state", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_state_event_source"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "motor_health_history",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("band", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("provisional", sa.Boolean(), nullable=False),
        sa.Column("highest_active_severity", sa.String(), nullable=True),
        sa.Column("breakdown_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_health_source"),
        sa.CheckConstraint("band IN ('Healthy','Good','Degraded','Poor','Critical')", name="ck_motor_health_band"),
        sa.CheckConstraint("status IN ('OK','PROVISIONAL','PROTECTIVE_TRIP')", name="ck_motor_health_status"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_motor_health_motor_source_ts", "motor_health_history", ["motor_id", "source", "ts"])

    op.create_table(
        "motor_alerts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(), nullable=True),
        sa.Column("alert_kind", sa.String(), nullable=False),
        sa.Column("rule_id", sa.String(), nullable=True),
        sa.Column("reason_code", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False),
        sa.Column("last_seen_ts", sa.DateTime(), nullable=False),
        sa.Column("cleared_ts", sa.DateTime(), nullable=True),
        sa.Column("auto_cleared", sa.Boolean(), nullable=False),
        sa.Column("acknowledged", sa.Boolean(), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("acknowledged_by", sa.String(length=64), nullable=True),
        sa.Column("reset_at", sa.DateTime(), nullable=True),
        sa.Column("reset_by", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_alert_source"),
        sa.CheckConstraint("status IN ('ACTIVE','CLEARED')", name="ck_motor_alert_status"),
        sa.CheckConstraint("severity IN ('WARNING','CRITICAL')", name="ck_motor_alert_severity"),
        sa.CheckConstraint("alert_kind IN ('RULE_WARNING','RULE_CRITICAL','ESCALATION','PROTECTIVE_TRIP')", name="ck_motor_alert_kind"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_motor_alert_motor_source_status_seen", "motor_alerts", ["motor_id", "source", "status", "last_seen_ts"])
    op.create_index("ix_motor_alert_dedup", "motor_alerts", ["motor_id", "source", "alert_kind", "rule_id", "reason_code"])

    op.create_table(
        "motor_alert_hit_history",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("alert_id", sa.String(), nullable=False),
        sa.Column("event_ts", sa.DateTime(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("reason_code", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("severity IN ('WARNING','CRITICAL')", name="ck_motor_alert_hit_severity"),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_alert_hit_source"),
        sa.ForeignKeyConstraint(["alert_id"], ["motor_alerts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_motor_alert_hit_alert_ts", "motor_alert_hit_history", ["alert_id", "event_ts"])

    op.create_table(
        "motor_runtime_state",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("motor_id", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("last_ts", sa.DateTime(), nullable=True),
        sa.Column("ewma_residual_K", sa.Float(), nullable=True),
        sa.Column("cusum_pos", sa.Float(), nullable=True),
        sa.Column("cusum_neg", sa.Float(), nullable=True),
        sa.Column("cycle_count_abnormal", sa.Float(), nullable=False),
        sa.Column("last_abnormal_cycle_ts", sa.DateTime(), nullable=True),
        sa.Column("above_high_flag", sa.Boolean(), nullable=False),
        sa.Column("degree_minutes_window", sa.Float(), nullable=False),
        sa.Column("degree_minutes_lifetime", sa.Float(), nullable=False),
        sa.Column("last_baseline_snapshot_id", sa.String(), nullable=True),
        sa.Column("protective_trip_latched", sa.Boolean(), nullable=False),
        sa.Column("protective_trip_rule", sa.String(), nullable=True),
        sa.Column("protective_clear_since", sa.DateTime(), nullable=True),
        sa.Column("rule_state", sa.JSON(), nullable=False),
        sa.Column("per_sensor_last_valid_ts", sa.JSON(), nullable=False),
        sa.Column("per_sensor_last_value", sa.JSON(), nullable=False),
        sa.Column("calibration_status", sa.String(), nullable=False),
        sa.Column("motor_state", sa.String(), nullable=False),
        sa.Column("motor_state_entered_at", sa.DateTime(), nullable=True),
        sa.Column("starting_entered_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_runtime_source"),
        sa.CheckConstraint("calibration_status IN ('default','calibrated')", name="ck_motor_runtime_calibration"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("motor_id", "source", name="uq_motor_runtime_motor_source"),
    )


def downgrade() -> None:
    op.drop_table("motor_runtime_state")
    op.drop_table("motor_alert_hit_history")
    op.drop_table("motor_alerts")
    op.drop_table("motor_health_history")
    op.drop_table("motor_state_events")
    op.drop_table("motor_baselines")
    op.drop_table("motor_rule_events")
    op.drop_table("motor_features")
    op.drop_table("motor_runs")
    op.drop_table("motor_readings")
