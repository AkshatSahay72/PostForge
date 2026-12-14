"""shop_recipe_history table for anti-repetition

Revision ID: 0006_shop_recipe_history
Revises: 0005_generic_shop_profile
Create Date: 2026-12-14
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_shop_recipe_history"
down_revision = "0005_generic_shop_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shop_recipe_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("shop_id", sa.Uuid(as_uuid=True), sa.ForeignKey("shops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("post_id", sa.Uuid(as_uuid=True), sa.ForeignKey("posts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("layout_family", sa.String(length=64), nullable=False),
        sa.Column("palette_strategy", sa.String(length=64), nullable=False),
        sa.Column("background_style", sa.String(length=64), nullable=False),
        sa.Column("type_pairing", sa.String(length=64), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False, server_default="42"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shop_recipe_history_shop_id", "shop_recipe_history", ["shop_id"])


def downgrade() -> None:
    op.drop_index("ix_shop_recipe_history_shop_id", table_name="shop_recipe_history")
    op.drop_table("shop_recipe_history")
