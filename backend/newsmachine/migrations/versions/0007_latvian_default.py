"""Latvian is the default language: new devices start in it and existing ones switch to it

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-02
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.alter_column("language", existing_type=sa.String(8), server_default="lv")
    op.execute("UPDATE devices SET language = 'lv'")


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch:
        batch.alter_column("language", existing_type=sa.String(8), server_default="en")
