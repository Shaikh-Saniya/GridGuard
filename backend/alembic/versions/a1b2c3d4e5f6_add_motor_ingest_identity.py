"""Add motor ingest identity and sampling interval.

Revision ID: a1b2c3d4e5f6
Revises: e6f7a8b9c0d1
"""

from alembic import op
import sqlalchemy as sa


revision = "a1b2c3d4e5f6"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("motor_readings") as batch_op:
        batch_op.add_column(sa.Column("boot_id", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("seq", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("interval_s", sa.Float(), nullable=True))
        batch_op.create_unique_constraint("uq_motor_readings_boot_seq", ["boot_id", "seq"])


def downgrade() -> None:
    with op.batch_alter_table("motor_readings") as batch_op:
        batch_op.drop_constraint("uq_motor_readings_boot_seq", type_="unique")
        batch_op.drop_column("interval_s")
        batch_op.drop_column("seq")
        batch_op.drop_column("boot_id")
