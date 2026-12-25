"""Phase 2 (Salesforce): add theory answer_type/max_chars/is_scored and mcq source_fact.

Revision ID: f7a8b9c0d1e2
Revises: e5f6a7b8c9d0
Create Date: 2026-12-18 15:35:00.000000
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f7a8b9c0d1e2"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("theory_questions") as batch_op:
        batch_op.add_column(sa.Column("answer_type", sa.String(length=20), nullable=False, server_default="text"))
        batch_op.add_column(sa.Column("max_chars", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("is_scored", sa.Boolean(), nullable=False, server_default=sa.true()))

    with op.batch_alter_table("mcq_questions") as batch_op:
        batch_op.add_column(sa.Column("source_fact", sa.String(length=80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("mcq_questions") as batch_op:
        batch_op.drop_column("source_fact")

    with op.batch_alter_table("theory_questions") as batch_op:
        batch_op.drop_column("is_scored")
        batch_op.drop_column("max_chars")
        batch_op.drop_column("answer_type")
