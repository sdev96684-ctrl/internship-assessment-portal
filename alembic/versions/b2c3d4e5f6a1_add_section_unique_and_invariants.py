"""Add invariant_violations_json to exam_sessions and unique section/question indexes.

Revision ID: b2c3d4e5f6a1
Revises: a1b2c3d4e5f7
Create Date: 2026-12-21
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a1"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("exam_sessions", sa.Column("invariant_violations_json", sa.Text(), nullable=True))
    op.create_index(
        "uq_candidate_mcq_section_q",
        "candidate_mcqs",
        ["candidate_id", "section_type", "question_id"],
        unique=True,
    )
    op.create_index(
        "uq_candidate_theory_q",
        "candidate_theory_answers",
        ["candidate_id", "question_id"],
        unique=True,
    )
    op.create_index(
        "uq_candidate_coding_p",
        "candidate_coding_problems",
        ["candidate_id", "problem_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_candidate_coding_p", table_name="candidate_coding_problems")
    op.drop_index("uq_candidate_theory_q", table_name="candidate_theory_answers")
    op.drop_index("uq_candidate_mcq_section_q", table_name="candidate_mcqs")
    op.drop_column("exam_sessions", "invariant_violations_json")

