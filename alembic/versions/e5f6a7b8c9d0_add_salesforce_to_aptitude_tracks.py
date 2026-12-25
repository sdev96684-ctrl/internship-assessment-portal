"""Phase 1 (Salesforce): add salesforce_developer to existing shared aptitude MCQs.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-18 15:10:00.000000
"""

from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TRACK_KEY = "salesforce_developer"


def upgrade() -> None:
    bind = op.get_bind()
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
