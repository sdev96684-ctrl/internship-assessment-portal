"""Targeted proofs for stability-sweep-partial requirements (P1 rollback, P2 session RL & stale seq, UTC guard)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from starlette.requests import Request

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ
from app.services.pool_health import materialize_all_sections
from app.services.rate_limiter import enforce_rate_limit, reset_in_memory_rate_limits
from app.services.section_guard import (
    accept_answer_seq,
    get_section_timing,
    reset_answer_seq_tracker,
)


def _make_request(cookie_token: str | None = None, ip: str = "203.0.113.10") -> Request:
    headers = [(b"x-forwarded-for", ip.encode("latin-1"))]
    if cookie_token:
        headers.append((b"cookie", f"candidate_session={cookie_token}".encode("latin-1")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/aptitude/answer",
        "headers": headers,
        "client": (ip, 12345),
    }
    return Request(scope)


def test_twenty_candidates_sharing_one_ip_do_not_throttle_each_other() -> None:
    """With by_candidate_session=True, 20 distinct sessions on one NAT IP each get their full quota."""
    reset_in_memory_rate_limits()
    for i in range(20):
        req = _make_request(cookie_token=f"session-token-{i}", ip="198.51.100.42")
        # limit=2 per window; each candidate uses 2 requests -> 40 total from same IP, zero 429s
        enforce_rate_limit(req, "aptitude_answer", max_requests=2, window_seconds=60, by_candidate_session=True)
        enforce_rate_limit(req, "aptitude_answer", max_requests=2, window_seconds=60, by_candidate_session=True)


def test_stale_seq_retry_is_ignored() -> None:
    """Older seq arriving after newer seq must return False so newer answer is never overwritten."""
    reset_answer_seq_tracker()
    assert accept_answer_seq("aptitude:999", 2) is True
    assert accept_answer_seq("aptitude:999", 1) is False
    assert accept_answer_seq("aptitude:999", 2) is True
    assert accept_answer_seq("aptitude:999", 3) is True
    assert accept_answer_seq("aptitude:999", 0) is False


def test_materialize_all_sections_rolls_back_on_error() -> None:
    """An exception halfway through materialize_all_sections must leave zero rows and no started timers."""
    with SessionLocal() as db:
        cand = Candidate(
            full_name="Rollback Probe",
            email="rollback.probe@example.com",
            phone="+919999900099",
            college="Test College",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage=8.5,
            track="python",
            session_token="rollback-probe-token",
            exam_status="READY",
        )
        db.add(cand)
        db.flush()
        sess = ExamSession(candidate_id=cand.id)
        db.add(sess)
        db.commit()
        db.refresh(cand)
        db.refresh(sess)

        with patch("app.services.theory_service.prepare_candidate_theory", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError, match="boom"):
                materialize_all_sections(db, cand, sess)

        assert db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id).count() == 0
        db.refresh(sess)
        assert sess.aptitude_started_at is None
        assert sess.theory_started_at is None
        assert sess.mcq_started_at is None
        assert sess.coding_started_at is None


def test_section_guard_utc_aware_math_handles_naive_and_extra_time() -> None:
    """Naive DB timestamps must be treated as UTC and include approved extra_time_minutes."""
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    cand = Candidate(
        full_name="UTC Probe",
        email="utc.probe@example.com",
        phone="+919999900098",
        college="Test College",
        degree="BTech",
        graduation_year=2026,
        cgpa_or_percentage=8.5,
        track="python",
        extra_time_minutes=5,
        session_token="utc-probe-token",
        exam_status="READY",
    )
    sess = ExamSession(
        candidate_id=1,
        aptitude_started_at=now_naive,
        aptitude_time_limit_minutes=7,
    )
    started, deadline, submitted = get_section_timing(None, cand, sess, "aptitude")  # type: ignore[arg-type]
    assert started is not None and started.tzinfo == timezone.utc
    assert deadline is not None and deadline.tzinfo == timezone.utc
    assert submitted is None
    assert (deadline - started) == timedelta(minutes=12)
