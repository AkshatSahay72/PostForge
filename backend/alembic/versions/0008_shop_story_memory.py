"""shop_facts, shop_memory, and shops.last_text_amount

Revision ID: 0008_shop_story_memory
Revises: 0007_shop_last_style_level
Create Date: 2026-12-15
"""

from alembic import op
import sqlalchemy as sa

revision = "0008_shop_story_memory"
down_revision = "0007_shop_last_style_level"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shops",
        sa.Column("last_text_amount", sa.String(length=24), nullable=False, server_default="normal"),
    )
    op.create_table(
        "shop_facts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("shop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.String(length=240), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False, server_default="general"),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="owner_edit"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="confirmed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shop_facts_shop_id", "shop_facts", ["shop_id"])
    op.create_index("ix_shop_facts_shop_status", "shop_facts", ["shop_id", "status"])

    op.create_table(
        "shop_memory",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("shop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("recent_topics", sa.JSON(), nullable=False),
        sa.Column("recent_products", sa.JSON(), nullable=False),
        sa.Column("last_hooks", sa.JSON(), nullable=False),
        sa.Column("last_openings", sa.JSON(), nullable=False),
        sa.Column("narrative_angles_used", sa.JSON(), nullable=False),
        sa.Column("last_post_date", sa.Date(), nullable=True),
        sa.Column("facts_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shop_memory_shop_id", "shop_memory", ["shop_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_shop_memory_shop_id", table_name="shop_memory")
    op.drop_table("shop_memory")
    op.drop_index("ix_shop_facts_shop_status", table_name="shop_facts")
    op.drop_index("ix_shop_facts_shop_id", table_name="shop_facts")
    op.drop_table("shop_facts")
    op.drop_column("shops", "last_text_amount")
