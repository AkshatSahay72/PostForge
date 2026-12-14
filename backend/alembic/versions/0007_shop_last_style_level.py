"""add last_style_level to shops

Revision ID: 0007_shop_last_style_level
Revises: 0006_shop_recipe_history
Create Date: 2026-12-15
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_shop_last_style_level"
down_revision = "0006_shop_recipe_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shops",
        sa.Column("last_style_level", sa.String(length=24), nullable=False, server_default="designed"),
    )


def downgrade() -> None:
    op.drop_column("shops", "last_style_level")
