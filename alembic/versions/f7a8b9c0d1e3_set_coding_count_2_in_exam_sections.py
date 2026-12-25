"""Set coding.question_count=2 and minutes_per_question=15.0 in exam_sections_config (all tracks)."""

from __future__ import annotations

import json
from alembic import op
import sqlalchemy as sa

revision = "f7a8b9c0d1e3"
down_revision = "e6f7a8b9c0d1"
branch_labels = None
depends_on = None


def _update_coding_cfg(count: int, mpq: float) -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text("SELECT value_json FROM app_settings WHERE key = 'exam_sections_config'")
    ).fetchone()
    if row and row[0]:
        try:
            data = json.loads(row[0])
        except json.JSONDecodeError:
            data = {}
        if isinstance(data, dict):
            changed = False
            for track_key, sections in data.items():
                if not isinstance(sections, list):
                    continue
                for sec in sections:
                    if isinstance(sec, dict) and sec.get("key") == "coding":
                        sec["question_count"] = count
                        sec["minutes_per_question"] = mpq
                        changed = True
            if changed:
                bind.execute(
                    sa.text("UPDATE app_settings SET value_json = :vj WHERE key = 'exam_sections_config'"),
                    {"vj": json.dumps(data)},
                )
    bind.execute(
        sa.text("UPDATE app_settings SET value_json = :vj WHERE key = 'coding_minutes_per_problem'"),
        {"vj": json.dumps(mpq)},
    )
    bind.execute(
        sa.text("UPDATE track_scopes SET coding_count = :cnt"),
        {"cnt": count},
    )


def upgrade() -> None:
    _update_coding_cfg(2, 15.0)


def downgrade() -> None:
    _update_coding_cfg(3, 13.5)
