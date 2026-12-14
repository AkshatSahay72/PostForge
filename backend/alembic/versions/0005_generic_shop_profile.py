"""generic shop profile what_we_sell and city

Revision ID: 0005_generic_shop_profile
Revises: 0004_photo_profile
Create Date: 2026-12-14
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_generic_shop_profile"
down_revision = "0004_photo_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shops", sa.Column("what_we_sell", sa.String(length=250), nullable=False, server_default=""))
    op.add_column("shops", sa.Column("city", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("brand_profiles", sa.Column("what_we_sell", sa.String(length=250), nullable=False, server_default=""))
    op.add_column("brand_profiles", sa.Column("city", sa.String(length=120), nullable=False, server_default=""))

    op.execute(
        "UPDATE shops SET what_we_sell = business_type WHERE what_we_sell = '' AND business_type <> 'retail'"
    )
    op.execute(
        "UPDATE brand_profiles SET what_we_sell = business_type WHERE what_we_sell = '' AND business_type <> 'retail'"
    )


def downgrade() -> None:
    op.drop_column("brand_profiles", "city")
    op.drop_column("brand_profiles", "what_we_sell")
    op.drop_column("shops", "city")
    op.drop_column("shops", "what_we_sell")
