"""Phase 3: Add multistage MCQ and free-navigation tracking columns.

Revision ID: e5f9a2b3c4d5
Revises: d4e8f9a1b2c3
Create Date: 2026-12-15 11:55:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "e5f9a2b3c4d5"
down_revision = "d4e8f9a1b2c3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    mcq_cols = {c["name"] for c in inspector.get_columns("candidate_mcqs")}
    if "stage_number" not in mcq_cols:
        op.add_column("candidate_mcqs", sa.Column("stage_number", sa.Integer(), server_default="1", nullable=False))
    if "marked_for_review" not in mcq_cols:
        op.add_column("candidate_mcqs", sa.Column("marked_for_review", sa.Boolean(), server_default=sa.false(), nullable=False))
    if "active_view_ms" not in mcq_cols:
        op.add_column("candidate_mcqs", sa.Column("active_view_ms", sa.Integer(), server_default="0", nullable=False))
    if "answer_change_count" not in mcq_cols:
        op.add_column("candidate_mcqs", sa.Column("answer_change_count", sa.Integer(), server_default="0", nullable=False))

    sess_cols = {c["name"] for c in inspector.get_columns("exam_sessions")}
    if "current_mcq_stage" not in sess_cols:
        op.add_column("exam_sessions", sa.Column("current_mcq_stage", sa.Integer(), server_default="1", nullable=False))
    if "total_mcq_stages" not in sess_cols:
        op.add_column("exam_sessions", sa.Column("total_mcq_stages", sa.Integer(), server_default="1", nullable=False))


def downgrade() -> None:
    op.drop_column("exam_sessions", "total_mcq_stages")
    op.drop_column("exam_sessions", "current_mcq_stage")
    op.drop_column("candidate_mcqs", "answer_change_count")
    op.drop_column("candidate_mcqs", "active_view_ms")
    op.drop_column("candidate_mcqs", "marked_for_review")
    op.drop_column("candidate_mcqs", "stage_number")
