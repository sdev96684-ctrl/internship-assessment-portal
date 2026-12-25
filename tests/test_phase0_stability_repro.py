"""Phase 0 stability repro tests (capture current S1-S4 gaps before fixing in Phases 1-4)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.config import get_settings
from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from tests.conftest import get_csrf_headers


def test_p2_sqlite_wal_mode_enabled_repro() -> None:
    """Reproduces S2: portal.db currently uses journal_mode='delete' instead of 'wal'."""
    db_path = Path("portal.db")
    if not db_path.exists():
        return
    conn = sqlite3.connect(str(db_path))
    mode = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
    conn.close()
    assert mode == "wal", f"Expected SQLite WAL mode to avoid lock errors, got '{mode}'"


def test_p3_admin_candidate_detail_has_chart_canvases_repro(client) -> None:
    """Reproduces S4: Overview & Skills tabs currently have zero Chart.js <canvas> elements."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        cand = Candidate(
            full_name="Chart Repro",
            email="chartrepro@example.com",
            phone="9998887776",
            college="T",
            degree="B.Tech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            track="dotnet_developer",
            exam_status="COMPLETED",
            session_token="chart-repro-tok",
            session_expires_at=now + timedelta(hours=2),
        )
        db.add(cand)
        db.flush()
        db.add(ExamSession(
            candidate_id=cand.id,
            aptitude_score=4, aptitude_total=5,
            theory_score=4.0, theory_max_score=5.0, theory_grading_status="graded",
            mcq_total_score=10, mcq_total_questions=12, coding_score_percent=80.0,
        ))
        db.commit()
        cid = cand.id

    settings = get_settings()
    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": settings.admin_username, "password": settings.admin_password}, headers=headers)
    ov = client.get(f"/admin/candidates/{cid}/overview")
    assert "<canvas" in ov.text, "Expected Chart.js <canvas> on Overview 'Score by Section' (S4)"
