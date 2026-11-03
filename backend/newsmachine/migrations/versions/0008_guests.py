"""guest devices and topics shared with guests

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-03
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.add_column(sa.Column("role", sa.String(10), nullable=False, server_default="owner"))
    with op.batch_alter_table("topics") as batch:
        batch.add_column(sa.Column("shared", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("topics") as batch:
        batch.drop_column("shared")
    with op.batch_alter_table("devices") as batch:
        batch.drop_column("role")
