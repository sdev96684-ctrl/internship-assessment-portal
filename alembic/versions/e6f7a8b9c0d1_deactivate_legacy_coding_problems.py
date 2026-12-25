"""Deactivate legacy L1-L3 track_code coding problems (keep rows for historic results)."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "e6f7a8b9c0d1"
down_revision = "d4e5f6a7b8c0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE coding_problems SET is_active = 0 "
            "WHERE slot = 'track_code' AND difficulty_level <= 3 AND is_active = 1"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE coding_problems SET is_active = 1 "
            "WHERE slot = 'track_code' AND difficulty_level <= 3 AND is_active = 0 "
            "AND guard_status != 'failed' AND review_status = 'approved'"
        )
    )
