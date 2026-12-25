"""Add is_synthetic flag to candidates table.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-16 17:35:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add is_synthetic column and index to candidates."""
    op.add_column(
        "candidates",
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_candidates_is_synthetic", "candidates", ["is_synthetic"], unique=False)


def downgrade() -> None:
    """Remove is_synthetic column and index from candidates."""
    with op.batch_alter_table("candidates") as batch_op:
        batch_op.drop_index("ix_candidates_is_synthetic")
        batch_op.drop_column("is_synthetic")
