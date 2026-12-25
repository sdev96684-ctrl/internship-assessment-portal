"""Phase 1: Canonicalize skill tags on questions, theory items, and coding problems.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-17
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.services.skill_service import canonicalize_skill_name

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    for tbl, cols, extra in (
        ("mcq_questions", ("primary_skill", "secondary_skill"), "WHERE section_type = 'technical_mcq'"),
        ("theory_questions", ("skill",), ""),
        ("coding_problems", ("primary_skill", "secondary_skill"), ""),
    ):
        col_sql = ", ".join(cols)
        rows = conn.execute(sa.text(f"SELECT id, track, {col_sql} FROM {tbl} {extra}")).fetchall()
        for row in rows:
            updates = {}
            for idx, col in enumerate(cols, start=2):
                val = row[idx]
                if val:
                    canon = canonicalize_skill_name(row[1], str(val), strict=False)
                    if canon != val:
                        updates[col] = canon
            if updates:
                set_clause = ", ".join(f"{k} = :{k}" for k in updates)
                updates["rid"] = row[0]
                conn.execute(sa.text(f"UPDATE {tbl} SET {set_clause} WHERE id = :rid"), updates)


def downgrade() -> None:
    # Normalization is lossless to canonical taxonomy casing; downgrade is a safe no-op.
    pass
