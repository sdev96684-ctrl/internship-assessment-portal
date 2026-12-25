"""Add aptitude and theory exam sections, theory bank/answers, and admin audit log.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-16 15:30:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add section columns, theory tables, and admin audit log."""
    op.add_column(
        "mcq_questions",
        sa.Column("section_type", sa.String(length=30), nullable=False, server_default="technical_mcq"),
    )
    op.add_column("mcq_questions", sa.Column("category", sa.String(length=60), nullable=True))
    op.add_column("mcq_questions", sa.Column("tracks_json", sa.Text(), nullable=True))
    op.create_index("ix_mcq_questions_section_type", "mcq_questions", ["section_type"], unique=False)
    op.create_index("ix_mcq_questions_category", "mcq_questions", ["category"], unique=False)

    op.add_column(
        "candidate_mcqs",
        sa.Column("section_type", sa.String(length=30), nullable=False, server_default="technical_mcq"),
    )
    op.create_index("ix_candidate_mcqs_section_type", "candidate_mcqs", ["section_type"], unique=False)

    op.add_column("exam_sessions", sa.Column("section_blueprint_json", sa.Text(), nullable=True))
    op.add_column("exam_sessions", sa.Column("aptitude_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("exam_sessions", sa.Column("aptitude_deadline_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("exam_sessions", sa.Column("aptitude_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "exam_sessions",
        sa.Column("aptitude_score", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("aptitude_total", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("aptitude_target_count", sa.Integer(), nullable=False, server_default="5"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("aptitude_time_limit_minutes", sa.Integer(), nullable=False, server_default="7"),
    )
    op.add_column("exam_sessions", sa.Column("theory_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("exam_sessions", sa.Column("theory_deadline_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("exam_sessions", sa.Column("theory_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "exam_sessions",
        sa.Column("theory_score", sa.Float(), nullable=False, server_default="0.0"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("theory_max_score", sa.Float(), nullable=False, server_default="0.0"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("theory_target_count", sa.Integer(), nullable=False, server_default="5"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("theory_time_limit_minutes", sa.Integer(), nullable=False, server_default="15"),
    )
    op.add_column(
        "exam_sessions",
        sa.Column("theory_grading_status", sa.String(length=30), nullable=False, server_default="pending"),
    )

    op.create_table(
        "theory_questions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("track", sa.String(length=50), nullable=False),
        sa.Column("topic", sa.String(length=80), nullable=False),
        sa.Column("skill", sa.String(length=80), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("model_answer", sa.Text(), nullable=False),
        sa.Column("key_points_json", sa.Text(), nullable=False),
        sa.Column("common_misconceptions_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("difficulty_level", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("review_status", sa.String(length=20), nullable=False, server_default="approved"),
        sa.Column("guard_status", sa.String(length=20), nullable=False, server_default="passed"),
        sa.Column("times_served", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_theory_questions_id", "theory_questions", ["id"], unique=False)
    op.create_index("ix_theory_questions_track", "theory_questions", ["track"], unique=False)
    op.create_index("ix_theory_questions_topic", "theory_questions", ["topic"], unique=False)
    op.create_index("ix_theory_questions_skill", "theory_questions", ["skill"], unique=False)
    op.create_index("ix_theory_questions_review_status", "theory_questions", ["review_status"], unique=False)
    op.create_index("ix_theory_questions_guard_status", "theory_questions", ["guard_status"], unique=False)

    op.create_table(
        "candidate_theory_answers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("pass1_json", sa.Text(), nullable=True),
        sa.Column("pass2_json", sa.Text(), nullable=True),
        sa.Column("pass1_score", sa.Float(), nullable=True),
        sa.Column("pass2_score", sa.Float(), nullable=True),
        sa.Column("final_score", sa.Float(), nullable=True),
        sa.Column("max_score", sa.Float(), nullable=False, server_default="5.0"),
        sa.Column("key_point_results_json", sa.Text(), nullable=True),
        sa.Column("flags_json", sa.Text(), nullable=True),
        sa.Column("model_name", sa.String(length=80), nullable=True),
        sa.Column("grading_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("override_score", sa.Float(), nullable=True),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column("override_by", sa.String(length=60), nullable=True),
        sa.Column("override_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["theory_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id", "question_id", name="uq_candidate_theory_question"),
    )
    op.create_index("ix_candidate_theory_answers_id", "candidate_theory_answers", ["id"], unique=False)
    op.create_index(
        "ix_candidate_theory_answers_candidate_id", "candidate_theory_answers", ["candidate_id"], unique=False
    )
    op.create_index("ix_candidate_theory_answers_status", "candidate_theory_answers", ["status"], unique=False)

    op.create_table(
        "admin_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("admin_username", sa.String(length=60), nullable=False),
        sa.Column("action_type", sa.String(length=60), nullable=False),
        sa.Column("target_type", sa.String(length=60), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admin_audit_logs_admin_username", "admin_audit_logs", ["admin_username"], unique=False)
    op.create_index("ix_admin_audit_logs_action_type", "admin_audit_logs", ["action_type"], unique=False)
    op.create_index("ix_admin_audit_logs_target_id", "admin_audit_logs", ["target_id"], unique=False)


def downgrade() -> None:
    """Revert section columns, theory tables, and admin audit log."""
    op.drop_index("ix_admin_audit_logs_target_id", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_action_type", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_admin_username", table_name="admin_audit_logs")
    op.drop_table("admin_audit_logs")

    op.drop_index("ix_candidate_theory_answers_status", table_name="candidate_theory_answers")
    op.drop_index("ix_candidate_theory_answers_candidate_id", table_name="candidate_theory_answers")
    op.drop_index("ix_candidate_theory_answers_id", table_name="candidate_theory_answers")
    op.drop_table("candidate_theory_answers")

    op.drop_index("ix_theory_questions_guard_status", table_name="theory_questions")
    op.drop_index("ix_theory_questions_review_status", table_name="theory_questions")
    op.drop_index("ix_theory_questions_skill", table_name="theory_questions")
    op.drop_index("ix_theory_questions_topic", table_name="theory_questions")
    op.drop_index("ix_theory_questions_track", table_name="theory_questions")
    op.drop_index("ix_theory_questions_id", table_name="theory_questions")
    op.drop_table("theory_questions")

    with op.batch_alter_table("exam_sessions") as batch_op:
        batch_op.drop_column("theory_grading_status")
        batch_op.drop_column("theory_time_limit_minutes")
        batch_op.drop_column("theory_target_count")
        batch_op.drop_column("theory_max_score")
        batch_op.drop_column("theory_score")
        batch_op.drop_column("theory_submitted_at")
        batch_op.drop_column("theory_deadline_at")
        batch_op.drop_column("theory_started_at")
        batch_op.drop_column("aptitude_time_limit_minutes")
        batch_op.drop_column("aptitude_target_count")
        batch_op.drop_column("aptitude_total")
        batch_op.drop_column("aptitude_score")
        batch_op.drop_column("aptitude_submitted_at")
        batch_op.drop_column("aptitude_deadline_at")
        batch_op.drop_column("aptitude_started_at")
        batch_op.drop_column("section_blueprint_json")

    with op.batch_alter_table("candidate_mcqs") as batch_op:
        batch_op.drop_index("ix_candidate_mcqs_section_type")
        batch_op.drop_column("section_type")

    with op.batch_alter_table("mcq_questions") as batch_op:
        batch_op.drop_index("ix_mcq_questions_category")
        batch_op.drop_index("ix_mcq_questions_section_type")
        batch_op.drop_column("tracks_json")
        batch_op.drop_column("category")
        batch_op.drop_column("section_type")
