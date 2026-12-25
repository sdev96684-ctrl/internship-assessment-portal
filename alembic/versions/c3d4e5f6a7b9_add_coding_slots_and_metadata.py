"""Phase 1 (.NET & 2-slot coding): add slot/language/estimated_minutes/datasets/rubric/concept_tags columns."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c3d4e5f6a7b9"
down_revision = "b2c3d4e5f6a1"
branch_labels = None
depends_on = None


def _has_column(table: str, column: str) -> bool:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    return any(col["name"] == column for col in insp.get_columns(table))


def upgrade() -> None:
    if not _has_column("coding_problems", "slot"):
        op.add_column("coding_problems", sa.Column("slot", sa.String(length=20), nullable=False, server_default="track_code"))
        op.create_index("ix_coding_problems_slot", "coding_problems", ["slot"], unique=False)
    if not _has_column("coding_problems", "language"):
        op.add_column("coding_problems", sa.Column("language", sa.String(length=30), nullable=False, server_default="python"))
    if not _has_column("coding_problems", "estimated_minutes"):
        op.add_column("coding_problems", sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="15"))
    if not _has_column("coding_problems", "datasets_json"):
        op.add_column("coding_problems", sa.Column("datasets_json", sa.Text(), nullable=True))
    if not _has_column("coding_problems", "rubric_json"):
        op.add_column("coding_problems", sa.Column("rubric_json", sa.Text(), nullable=True))
    if not _has_column("coding_problems", "concept_tags_json"):
        op.add_column("coding_problems", sa.Column("concept_tags_json", sa.Text(), nullable=True))

    if not _has_column("candidate_coding_problems", "slot"):
        op.add_column("candidate_coding_problems", sa.Column("slot", sa.String(length=20), nullable=True))
    if not _has_column("candidate_coding_problems", "static_review_json"):
        op.add_column("candidate_coding_problems", sa.Column("static_review_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("candidate_coding_problems") as batch_op:
        for col in ("static_review_json", "slot"):
            if _has_column("candidate_coding_problems", col):
                batch_op.drop_column(col)

    with op.batch_alter_table("coding_problems") as batch_op:
        for col in ("concept_tags_json", "rubric_json", "datasets_json", "estimated_minutes", "language"):
            if _has_column("coding_problems", col):
                batch_op.drop_column(col)
        if _has_column("coding_problems", "slot"):
            batch_op.drop_index("ix_coding_problems_slot")
            batch_op.drop_column("slot")
