"""Phase 2 stability tests (P2): SQLite WAL mode, busy_timeout, separate rate-limit bucket, and JS retry/queue."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def test_sqlite_wal_mode_and_busy_timeout_configured() -> None:
    db_src = Path("app/database.py").read_text(encoding="utf-8")
    assert "PRAGMA journal_mode=WAL" in db_src
    assert "PRAGMA busy_timeout=15000" in db_src

    db_path = Path("portal.db")
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
        conn.close()
        assert mode == "wal", f"Expected portal.db in WAL mode, got '{mode}'"


def test_mcq_exam_js_has_retry_queue_and_beforeunload_guard() -> None:
    js = Path("app/static/js/mcq_exam.js").read_text(encoding="utf-8")
    assert "_postAnswerWithRetry" in js
    assert "localStorage.setItem" in js
    assert "beforeunload" in js
    assert "Retrying..." in js
    assert "Not saved" in js


def test_aptitude_uses_separate_rate_limit_bucket() -> None:
    exam_src = Path("app/routers/exam.py").read_text(encoding="utf-8")
    assert '"aptitude_answer"' in exam_src
