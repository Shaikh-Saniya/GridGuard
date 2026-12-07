"""Add replay_runs and replay_events tables."""

from alembic import op
import sqlalchemy as sa

revision = "c9e4a1b2d3f4"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "replay_runs",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("speed", sa.String(), nullable=False),
        sa.Column("current_index", sa.Integer(), nullable=False),
        sa.Column("total_readings", sa.Integer(), nullable=False),
        sa.Column("last_seq", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
    )
    op.create_index("ix_replay_runs_run_id", "replay_runs", ["run_id"], unique=True)
    op.create_index("ix_replay_runs_case_id", "replay_runs", ["case_id"], unique=False)
    op.create_index("ix_replay_runs_device_id", "replay_runs", ["device_id"], unique=False)

    op.create_table(
        "replay_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("source_timestamp", sa.String(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "seq", name="uq_replay_events_run_seq"),
    )
    op.create_index("ix_replay_events_run_id", "replay_events", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_replay_events_run_id", table_name="replay_events")
    op.drop_table("replay_events")
    op.drop_index("ix_replay_runs_device_id", table_name="replay_runs")
    op.drop_index("ix_replay_runs_case_id", table_name="replay_runs")
    op.drop_index("ix_replay_runs_run_id", table_name="replay_runs")
    op.drop_table("replay_runs")
