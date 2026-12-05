"""Add SIMULATION motor source support.

Revision ID: b7c1d2e3f4a5
Revises: 4c2a1f7e9b10
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "b7c1d2e3f4a5"
down_revision = "4c2a1f7e9b10"
branch_labels = None
depends_on = None


SOURCE_CHECKS = (
    ("motor_readings", "ck_motor_reading_source"),
    ("motor_features", "ck_motor_feature_source"),
    ("motor_rule_events", "ck_motor_rule_event_source"),
    ("motor_runs", "ck_motor_run_source"),
    ("motor_baselines", "ck_motor_baseline_source"),
    ("motor_state_events", "ck_motor_state_event_source"),
    ("motor_health_history", "ck_motor_health_source"),
    ("motor_alerts", "ck_motor_alert_source"),
    ("motor_alert_hit_history", "ck_motor_alert_hit_source"),
    ("motor_runtime_state", "ck_motor_runtime_source"),
)


def upgrade() -> None:
    for table_name, constraint_name in SOURCE_CHECKS:
        with op.batch_alter_table(table_name) as batch_op:
            try:
                batch_op.drop_constraint(constraint_name, type_="check")
            except Exception:
                pass
            batch_op.create_check_constraint(
                constraint_name,
                "source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')",
            )


def downgrade() -> None:
    for table_name, constraint_name in SOURCE_CHECKS:
        with op.batch_alter_table(table_name) as batch_op:
            try:
                batch_op.drop_constraint(constraint_name, type_="check")
            except Exception:
                pass
            batch_op.create_check_constraint(
                constraint_name,
                "source IN ('LIVE','DUMMY','RECORDED','REPLAY')",
            )
