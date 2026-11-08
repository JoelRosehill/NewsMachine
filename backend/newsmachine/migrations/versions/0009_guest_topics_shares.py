"""per-topic guest links and access, public share links, test notification target

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-06
"""
import secrets
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("topics") as batch:
        batch.add_column(sa.Column("guest_token", sa.String(64), nullable=True))
        batch.create_index("ix_topics_guest_token", ["guest_token"], unique=True)
    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("device_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_notifications_device_id", "devices", ["device_id"], ["id"],
                                 ondelete="SET NULL")

    op.create_table(
        "guest_access",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("device_id", sa.Integer(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic_id", sa.Integer(), sa.ForeignKey("topics.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notify", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("device_id", "topic_id", name="uq_guest_access_device_topic"),
    )
    op.create_index("ix_guest_access_device_id", "guest_access", ["device_id"])
    op.create_index("ix_guest_access_topic_id", "guest_access", ["topic_id"])

    op.create_table(
        "share_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("report_id", sa.Integer(), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("story_key", sa.String(200), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("report_id", "story_key", name="uq_share_links_report_story"),
    )
    op.create_index("ix_share_links_report_id", "share_links", ["report_id"])

    # Backfill: every shared topic gets a stable token, and every guest device already in gets access to it.
    bind = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    shared = bind.execute(sa.text("SELECT id FROM topics WHERE shared = 1")).fetchall()
    guests = bind.execute(sa.text("SELECT id FROM devices WHERE role = 'guest'")).fetchall()
    for (topic_id,) in shared:
        bind.execute(sa.text("UPDATE topics SET guest_token = :token WHERE id = :id"),
                     {"token": secrets.token_urlsafe(18), "id": topic_id})
        for (device_id,) in guests:
            bind.execute(
                sa.text("INSERT INTO guest_access (device_id, topic_id, notify, created_at) "
                        "VALUES (:device_id, :topic_id, :notify, :created_at)"),
                {"device_id": device_id, "topic_id": topic_id, "notify": False, "created_at": now},
            )


def downgrade() -> None:
    op.drop_table("share_links")
    op.drop_table("guest_access")
    with op.batch_alter_table("notifications") as batch:
        batch.drop_column("device_id")
    op.drop_index("ix_topics_guest_token", table_name="topics")
    with op.batch_alter_table("topics") as batch:
        batch.drop_column("guest_token")
