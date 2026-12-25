"""Add practical_tasks, practical_invites, practical_submissions, and practical_reviews tables.

Revision ID: a1b2c3d4e5f7
Revises: f7a8b9c0d1e2
Create Date: 2026-12-18
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, Sequence[str], None] = "f7a8b9c0d1e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "practical_tasks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("track", sa.String(length=50), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("brief_markdown", sa.Text(), nullable=False),
        sa.Column("requirements_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("deliverables_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("rubric_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("pdf_asset_path", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("track"),
    )
    op.create_index("ix_practical_tasks_track", "practical_tasks", ["track"], unique=True)

    op.create_table(
        "practical_invites",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="invited"),
        sa.Column("invited_by", sa.String(length=100), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["practical_tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_practical_invites_candidate_id", "practical_invites", ["candidate_id"], unique=True)
    op.create_index("ix_practical_invites_token_hash", "practical_invites", ["token_hash"], unique=True)
    op.create_index("ix_practical_invites_status", "practical_invites", ["status"], unique=False)

    op.create_table(
        "practical_submissions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("invite_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("files_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("links_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invite_id"], ["practical_invites.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_practical_submissions_candidate_id", "practical_submissions", ["candidate_id"], unique=False)
    op.create_index("ix_practical_submissions_invite_id", "practical_submissions", ["invite_id"], unique=False)

    op.create_table(
        "practical_reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("reviewer", sa.String(length=100), nullable=False),
        sa.Column("rubric_scores_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("deliverables_check_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("total_percent", sa.Float(), nullable=False, server_default="0"),
        sa.Column("verdict", sa.String(length=20), nullable=False, server_default="hold"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("candidate_id"),
    )
    op.create_index("ix_practical_reviews_candidate_id", "practical_reviews", ["candidate_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_practical_reviews_candidate_id", table_name="practical_reviews")
    op.drop_table("practical_reviews")
    op.drop_index("ix_practical_submissions_invite_id", table_name="practical_submissions")
    op.drop_index("ix_practical_submissions_candidate_id", table_name="practical_submissions")
    op.drop_table("practical_submissions")
    op.drop_index("ix_practical_invites_status", table_name="practical_invites")
    op.drop_index("ix_practical_invites_token_hash", table_name="practical_invites")
    op.drop_index("ix_practical_invites_candidate_id", table_name="practical_invites")
    op.drop_table("practical_invites")
    op.drop_index("ix_practical_tasks_track", table_name="practical_tasks")
    op.drop_table("practical_tasks")
