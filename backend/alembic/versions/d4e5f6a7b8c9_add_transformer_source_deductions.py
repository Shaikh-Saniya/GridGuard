"""Add individual transformer deduction fields to Layer 3 source events.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""

from alembic import op
import sqlalchemy as sa


revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "layer_source_events",
        sa.Column("rule_id", sa.String(), nullable=True),
    )
    op.add_column(
        "layer_source_events",
        sa.Column("individual_deduction", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("layer_source_events", "individual_deduction")
    op.drop_column("layer_source_events", "rule_id")
