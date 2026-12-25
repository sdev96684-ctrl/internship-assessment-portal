"""Regression tests for Phase 6: 2.1 (coding code-change history and admin viewer)."""

import time
import uuid
from datetime import datetime, timezone

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodeSnapshot, CodingProblem
from app.models.exam import ExamSession
from app.services.code_history import (
    compute_version_diff,
    get_assignment_code_history,
    normalize_code_tokens,
    record_code_snapshot,
)
from app.services.coding_service import assign_coding_problems
from tests.conftest import get_csrf_headers


def _setup_coding_candidate(db):
    cand = Candidate(
        full_name="History Tester",
        email=f"hist_{uuid.uuid4().hex[:8]}@example.com",
        phone="9876543210",
        college="Test College",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        track="python",
        resume_status="READY",
        exam_status="CODING_IN_PROGRESS",
        consent_given=True,
        session_token=uuid.uuid4().hex,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    sess = ExamSession(
        candidate_id=cand.id,
        exam_mode="fixed",
        mcq_started_at=datetime.now(timezone.utc),
        mcq_submitted_at=datetime.now(timezone.utc),
        coding_started_at=datetime.now(timezone.utc),
        coding_deadline_at=datetime.fromtimestamp(time.time() + 2400, tz=timezone.utc),
    )
    db.add(sess)
    db.commit()
    assigns = assign_coding_problems(db, cand, target_count=2)
    prob = db.query(CodingProblem).filter(CodingProblem.id == assigns[0].problem_id).first()
    return cand, assigns[0], prob


def test_normalization_ignores_comments_and_whitespace():
    """Python AST normalization ignores comments/whitespace; SQL normalization ignores case/comments/whitespace."""
    h1, _, _ = normalize_code_tokens("def f(x):\n    return x + 1\n", "python")
    h2, _, _ = normalize_code_tokens("# comment\ndef f(x):\n    # another comment\n    return   x+1\n", "python")
    assert h1 == h2

    s1, _, _ = normalize_code_tokens("SELECT id, name FROM users WHERE id = 1;", "sql")
    s2, _, _ = normalize_code_tokens("-- fetch user\nselect  id , name  from USERS where id=1;", "sql")
    assert s1 == s2


def test_whitespace_skipped_large_insert_and_cap_thinning():
    """Whitespace-only edits are skipped, large inserts are flagged, and cap=40 preserves first/last/flagged."""
    db = SessionLocal()
    try:
        cand, assign, prob = _setup_coding_candidate(db)

        # v1: initial meaningful edit
        s1 = record_code_snapshot(db, cand, assign, prob, "def solve(a):\n    return a\n", trigger="idle", seconds_since_open=10)
        assert s1 is not None

        # Comment-only / whitespace-only edit -> must NOT be stored
        s_ws = record_code_snapshot(db, cand, assign, prob, "# added comment\ndef solve(a):\n    return   a\n", trigger="idle", seconds_since_open=20)
        assert s_ws is None

        # v2: large insert flagged
        big_code = "def solve(a):\n    total = 0\n    for x in a:\n        if x > 0:\n            total += x\n    return total\n"
        s2 = record_code_snapshot(
            db, cand, assign, prob, big_code, trigger="large_insert", seconds_since_open=35, is_large_insert=True
        )
        assert s2 is not None
        assert s2.flag_large_insert is True

        # Add 45 more distinct versions to trigger cap=40 thinning
        for k in range(1, 46):
            code_k = f"def solve(a):\n    val = {k}\n    return sum(a) + val\n"
            record_code_snapshot(db, cand, assign, prob, code_k, trigger="idle", seconds_since_open=40 + k)

        kept = (
            db.query(CodeSnapshot)
            .filter(CodeSnapshot.assignment_id == assign.id)
            .order_by(CodeSnapshot.sequence_no.asc())
            .all()
        )
        assert len(kept) == 40
        assert kept[0].id == s1.id  # first kept
        assert any(r.id == s2.id for r in kept)  # flagged kept
        assert kept[-1].sequence_no == 47  # last kept
    finally:
        db.close()


def test_candidate_blocked_and_admin_history_diff(client):
    """Candidate session cannot read code history; admin session gets timeline, summary, and diff."""
    db = SessionLocal()
    try:
        cand, assign, prob = _setup_coding_candidate(db)
        client.cookies.set("candidate_session", cand.session_token)
        csrf = get_csrf_headers(client)

        r1 = client.post(
            "/api/coding/snapshot",
            json={
                "assignment_id": assign.id,
                "code": "def solve(x):\n    return x\n",
                "trigger": "idle",
                "seconds_since_open": 12,
            },
            headers=csrf,
        )
        assert r1.status_code == 200
        assert r1.json() == {"status": "recorded"}

        r2 = client.post(
            "/api/coding/snapshot",
            json={
                "assignment_id": assign.id,
                "code": "def solve(x):\n    return x * 2\n",
                "trigger": "submit",
                "seconds_since_open": 45,
            },
            headers=csrf,
        )
        assert r2.status_code == 200
        assert r2.json() == {"status": "recorded"}

        # Candidate must NOT be able to read admin code history endpoint
        blocked = client.get(f"/admin/candidates/{cand.id}/code-history/{assign.id}", follow_redirects=False)
        assert blocked.status_code == 303
        assert "/admin/login" in blocked.headers["location"]

        # Log in as admin
        login_resp = client.post(
            "/admin/login",
            data={"username": "admin", "password": "admin12345"},
            headers=csrf,
            follow_redirects=False,
        )
        assert login_resp.status_code == 303

        hist_resp = client.get(f"/admin/candidates/{cand.id}/code-history/{assign.id}?v_a=1&v_b=2")
        assert hist_resp.status_code == 200
        data = hist_resp.json()
        assert data["count"] == 2
        assert "2 meaningful revision(s)" in data["summary"]
        assert "-    return x" in data["diff"]
        assert "+    return x * 2" in data["diff"]

        # Also verify computed diff helper directly
        assert "+    return x * 2" in compute_version_diff(data["versions"][0]["code"], data["versions"][1]["code"])
    finally:
        db.close()
