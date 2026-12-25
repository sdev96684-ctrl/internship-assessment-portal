"""Urgent: Add generation_attempts table and set default exam_mode to fixed_all_visible.

Revision ID: a1b2c3d4e5f6
Revises: f6a1b2c3d4e5
Create Date: 2026-12-15 17:45:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "a1b2c3d4e5f6"
down_revision = "f6a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if "generation_attempts" not in tables:
        op.create_table(
            "generation_attempts",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("attempt_number", sa.Integer(), nullable=False),
            sa.Column("prompt_strategy", sa.String(length=40), nullable=False),
            sa.Column("duration_ms", sa.Integer(), nullable=False),
            sa.Column("raw_output_length", sa.Integer(), nullable=False),
            sa.Column("raw_output_preview", sa.Text(), nullable=False),
            sa.Column("parse_ok", sa.Boolean(), nullable=False),
            sa.Column("rejected_reason", sa.Text(), nullable=False),
            sa.Column("accepted", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_generation_attempts_candidate_id"), "generation_attempts", ["candidate_id"], unique=False)

    if "app_settings" in tables:
        op.execute(
            sa.text("UPDATE app_settings SET value_json = '\"fixed_all_visible\"' WHERE key = 'exam_mode'")
        )


def downgrade() -> None:
    op.drop_index(op.f("ix_generation_attempts_candidate_id"), table_name="generation_attempts")
    op.drop_table("generation_attempts")
