"""Add photo_profile JSON column to photos

Revision ID: 0004_photo_profile
Revises: 0003_presence_coach
Create Date: 2026-12-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_photo_profile"
down_revision: Union[str, Sequence[str], None] = "0003_presence_coach"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("photos", sa.Column("photo_profile", json_type, nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "photo_profile")
