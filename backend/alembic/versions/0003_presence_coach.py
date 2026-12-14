"""Add Presence Coach tables

Revision ID: 0003_presence_coach
Revises: 0002_photo_cutout_and_enhanced
Create Date: 2026-12-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_presence_coach"
down_revision: Union[str, Sequence[str], None] = "0002_photo_cutout_and_enhanced"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "ig_connections",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "shop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("shops.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("ig_user_id", sa.String(128), nullable=False),
        sa.Column("username", sa.String(128), nullable=False, server_default=""),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="connected"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ig_connections_shop_id", "ig_connections", ["shop_id"], unique=True)

    op.create_table(
        "ig_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "shop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("shops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(32), nullable=False, server_default="instagram_api"),
        sa.Column("metrics", json_type, nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ig_snapshots_shop_id", "ig_snapshots", ["shop_id"])
    op.create_index("ix_ig_snapshots_fetched_at", "ig_snapshots", ["fetched_at"])

    op.create_table(
        "presence_reports",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "shop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("shops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "snapshot_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("ig_snapshots.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("subscores", json_type, nullable=False),
        sa.Column("findings", json_type, nullable=False),
        sa.Column("advice", json_type, nullable=False),
        sa.Column("language", sa.String(16), nullable=False, server_default="en"),
        sa.Column("confidence", sa.String(16), nullable=False, server_default="high"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_presence_reports_shop_id", "presence_reports", ["shop_id"])
    op.create_index("ix_presence_reports_created_at", "presence_reports", ["created_at"])

    op.create_table(
        "weekly_plans",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "shop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("shops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("items", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_weekly_plans_shop_id", "weekly_plans", ["shop_id"])
    op.create_index("ix_weekly_plans_week_start", "weekly_plans", ["week_start"])

    op.create_table(
        "plan_tasks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "shop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("shops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "plan_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("weekly_plans.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "report_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("presence_reports.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("type", sa.String(32), nullable=False, server_default="action"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("linked_template_id", sa.String(80), nullable=True),
        sa.Column("prefill", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_plan_tasks_shop_id", "plan_tasks", ["shop_id"])


def downgrade() -> None:
    op.drop_table("plan_tasks")
    op.drop_table("weekly_plans")
    op.drop_table("presence_reports")
    op.drop_table("ig_snapshots")
    op.drop_table("ig_connections")
