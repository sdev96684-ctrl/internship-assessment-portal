"""Phase 4: Add approach_notes, test_results_json, flag_starter_unchanged, and coding_run_logs.

Revision ID: f6a1b2c3d4e5
Revises: e5f9a2b3c4d5
Create Date: 2026-12-15 12:15:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "f6a1b2c3d4e5"
down_revision = "e5f9a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    prob_cols = {c["name"] for c in inspector.get_columns("coding_problems")}
    if "approach_notes" not in prob_cols:
        op.add_column("coding_problems", sa.Column("approach_notes", sa.Text(), server_default="", nullable=False))

    assign_cols = {c["name"] for c in inspector.get_columns("candidate_coding_problems")}
    if "test_results_json" not in assign_cols:
        op.add_column("candidate_coding_problems", sa.Column("test_results_json", sa.Text(), nullable=True))

    snap_cols = {c["name"] for c in inspector.get_columns("code_snapshots")}
    if "flag_starter_unchanged" not in snap_cols:
        op.add_column("code_snapshots", sa.Column("flag_starter_unchanged", sa.Boolean(), server_default=sa.false(), nullable=False))

    if "coding_run_logs" not in tables:
        op.create_table(
            "coding_run_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("candidate_id", sa.Integer(), nullable=False),
            sa.Column("assignment_id", sa.Integer(), nullable=False),
            sa.Column("problem_id", sa.Integer(), nullable=False),
            sa.Column("action_type", sa.String(length=20), nullable=False),
            sa.Column("code_hash", sa.String(length=64), nullable=False),
            sa.Column("changed_since_prev", sa.Boolean(), nullable=False),
            sa.Column("passed_count", sa.Integer(), nullable=False),
            sa.Column("total_count", sa.Integer(), nullable=False),
            sa.Column("error_type", sa.String(length=60), nullable=True),
            sa.Column("execution_time_ms", sa.Integer(), nullable=False),
            sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["assignment_id"], ["candidate_coding_problems.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["problem_id"], ["coding_problems.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(op.f("ix_coding_run_logs_assignment_id"), "coding_run_logs", ["assignment_id"], unique=False)
        op.create_index(op.f("ix_coding_run_logs_candidate_id"), "coding_run_logs", ["candidate_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_coding_run_logs_candidate_id"), table_name="coding_run_logs")
    op.drop_index(op.f("ix_coding_run_logs_assignment_id"), table_name="coding_run_logs")
    op.drop_table("coding_run_logs")
    op.drop_column("code_snapshots", "flag_starter_unchanged")
    op.drop_column("candidate_coding_problems", "test_results_json")
    op.drop_column("coding_problems", "approach_notes")
