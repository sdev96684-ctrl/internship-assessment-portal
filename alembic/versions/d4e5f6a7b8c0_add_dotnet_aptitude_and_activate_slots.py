"""Add dotnet_developer to shared aptitude MCQs and activate SQL/Apex slot coding problems."""

from __future__ import annotations

import json
from alembic import op
import sqlalchemy as sa

revision = "d4e5f6a7b8c0"
down_revision = "c3d4e5f6a7b9"
branch_labels = None
depends_on = None

_TRACK_KEY = "dotnet_developer"


def upgrade() -> None:
    bind = op.get_bind()
    # 1. Add dotnet_developer to all shared aptitude MCQs
    rows = bind.execute(
        sa.text("SELECT id, tracks_json FROM mcq_questions WHERE section_type = 'aptitude'")
    ).fetchall()
    for row_id, raw_json in rows:
        try:
            tracks = json.loads(raw_json) if raw_json else []
        except json.JSONDecodeError:
            tracks = []
        if isinstance(tracks, list) and _TRACK_KEY not in tracks:
            tracks.append(_TRACK_KEY)
            bind.execute(
                sa.text("UPDATE mcq_questions SET tracks_json = :tj WHERE id = :qid"),
                {"tj": json.dumps(tracks), "qid": row_id},
            )

    # 2. Reactivate shared SQL slot and Apex static-review problems that failed the old 5..8 hidden_cases_count rule
    bind.execute(
        sa.text(
            "UPDATE coding_problems SET is_active = 1, guard_status = 'passed', guard_reason = '' "
            "WHERE (slot = 'sql' OR problem_type = 'apex') "
            "AND guard_reason LIKE '%hidden_cases_count%'"
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text("SELECT id, tracks_json FROM mcq_questions WHERE section_type = 'aptitude'")
    ).fetchall()
    for row_id, raw_json in rows:
        try:
            tracks = json.loads(raw_json) if raw_json else []
        except json.JSONDecodeError:
            tracks = []
        if isinstance(tracks, list) and _TRACK_KEY in tracks:
            tracks = [t for t in tracks if t != _TRACK_KEY]
            bind.execute(
                sa.text("UPDATE mcq_questions SET tracks_json = :tj WHERE id = :qid"),
                {"tj": json.dumps(tracks), "qid": row_id},
            )
