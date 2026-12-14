"""Add original_key and cutout_key to photos

Revision ID: 0002_photo_cutout_and_enhanced
Revises: 0001_initial_schema
Create Date: 2026-12-14 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_photo_cutout_and_enhanced"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("photos", sa.Column("original_key", sa.String(512), nullable=True))
    op.add_column("photos", sa.Column("cutout_key", sa.String(512), nullable=True))


def downgrade() -> None:
    op.drop_column("photos", "cutout_key")
    op.drop_column("photos", "original_key")
