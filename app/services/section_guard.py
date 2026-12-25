"""Unified server-side section timer guard, auto-lock/sweeper, and exam invariants."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.mcq import CandidateMCQ
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion
from app.services.runtime_settings import get_runtime_setting
from app.services.section_service import get_next_section_url, get_session_sections

logger = logging.getLogger(__name__)

_SEQ_LOCK = threading.Lock()
_LAST_SEEN_SEQ: dict[str, int] = {}


def accept_answer_seq(scope_key: str, seq: int | None) -> bool:
    """Return True if write should be applied; False if `seq` is older than a previously applied write."""
    if seq is None:
        return True
    with _SEQ_LOCK:
        prev = _LAST_SEEN_SEQ.get(scope_key)
        if prev is not None and seq < prev:
            return False
        _LAST_SEEN_SEQ[scope_key] = seq
        return True


def reset_answer_seq_tracker() -> None:
    """Clear in-memory sequence tracker (intended for unit tests)."""
    with _SEQ_LOCK:
        _LAST_SEEN_SEQ.clear()


class SectionExpiredError(Exception):
    """Raised when a timed section write arrives after deadline+grace or on a locked section."""

    def __init__(self, section_key: str, next_url: str, detail: str = "Section time has expired or section is locked."):
        super().__init__(detail)
        self.code = "section_expired"
        self.section_key = section_key
        self.next_url = next_url
        self.detail = detail


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def get_section_timing(
    db: Session,
    candidate: Candidate,
    session: ExamSession,
    section_key: str,
) -> tuple[datetime | None, datetime | None, datetime | None]:
    """Return (started_at, effective_deadline_at, submitted_at) using frozen minutes + approved extra time."""
    extra_min = int(candidate.extra_time_minutes or 0)
    if section_key == "aptitude":
        started = _aware(session.aptitude_started_at)
        stored_dl = _aware(session.aptitude_deadline_at)
        submitted = _aware(session.aptitude_submitted_at)
        minutes = int(session.aptitude_time_limit_minutes or 7)
    elif section_key == "theory":
        started = _aware(session.theory_started_at)
        stored_dl = _aware(session.theory_deadline_at)
        submitted = _aware(session.theory_submitted_at)
        minutes = int(session.theory_time_limit_minutes or 15)
    elif section_key == "technical_mcq":
        started = _aware(session.mcq_started_at)
        stored_dl = _aware(session.mcq_deadline_at)
        submitted = _aware(session.mcq_submitted_at)
        minutes = int(session.mcq_time_limit_minutes or 15)
    elif section_key == "coding":
        started = _aware(session.coding_started_at)
        stored_dl = _aware(session.coding_deadline_at)
        submitted = _aware(session.coding_submitted_at)
        minutes = int(session.coding_time_limit_minutes or 40)
    else:
        return None, None, None

    if started is not None:
        computed_dl = started + timedelta(minutes=minutes + extra_min)
        if stored_dl is not None:
            # Respect whichever is later (if extra time was added dynamically or test set a tighter deadline)
            deadline = stored_dl + timedelta(minutes=extra_min) if (stored_dl - started) < timedelta(minutes=minutes) else max(stored_dl, computed_dl)
            # If test explicitly set a tight deadline (e.g. deadline = now - 1s), honor stored_dl + extra_min
            if stored_dl < started + timedelta(minutes=minutes):
                deadline = stored_dl + timedelta(minutes=extra_min)
        else:
            deadline = computed_dl
    else:
        deadline = stored_dl
    return started, deadline, submitted


def check_invariants(
    db: Session,
    candidate: Candidate,
    session: ExamSession,
    stage: str,
) -> list[str]:
    """Verify frozen section counts, zero duplicates, and zero unscored profile notes in theory."""
    violations: list[str] = []
    sections = get_session_sections(db, session, candidate.track)
    enabled_map = {s["key"]: s for s in sections if s.get("enabled", True)}

    if "aptitude" in enabled_map and session.aptitude_started_at is not None:
        apt_rows = db.query(CandidateMCQ).filter(
            CandidateMCQ.candidate_id == candidate.id,
            CandidateMCQ.section_type == "aptitude",
        ).all()
        expected = int(session.aptitude_target_count or enabled_map["aptitude"].get("question_count", 5))
        if len(apt_rows) != expected:
            violations.append(f"[{stage}] aptitude count={len(apt_rows)} != frozen={expected}")
        if len({r.question_id for r in apt_rows}) != len(apt_rows):
            violations.append(f"[{stage}] aptitude contains duplicate question IDs")

    if "theory" in enabled_map and session.theory_started_at is not None:
        th_rows = (
            db.query(CandidateTheoryAnswer, TheoryQuestion)
            .join(TheoryQuestion, CandidateTheoryAnswer.question_id == TheoryQuestion.id)
            .filter(CandidateTheoryAnswer.candidate_id == candidate.id)
            .all()
        )
        expected = int(session.theory_target_count or enabled_map["theory"].get("question_count", 5))
        if len(th_rows) != expected:
            violations.append(f"[{stage}] theory count={len(th_rows)} != frozen={expected}")
        if any(not tq.is_scored for _a, tq in th_rows):
            violations.append(f"[{stage}] theory contains unscored profile_note rows")
        if len({a.question_id for a, _tq in th_rows}) != len(th_rows):
            violations.append(f"[{stage}] theory contains duplicate question IDs")

    if "technical_mcq" in enabled_map and session.mcq_started_at is not None:
        mcq_rows = db.query(CandidateMCQ).filter(
            CandidateMCQ.candidate_id == candidate.id,
            CandidateMCQ.section_type == "technical_mcq",
        ).all()
        expected = int(session.mcq_target_count or enabled_map["technical_mcq"].get("question_count", 12))
        if len(mcq_rows) != expected:
            violations.append(f"[{stage}] technical_mcq count={len(mcq_rows)} != frozen={expected}")
        if len({r.question_id for r in mcq_rows}) != len(mcq_rows):
            violations.append(f"[{stage}] technical_mcq contains duplicate question IDs")

    if "coding" in enabled_map and session.coding_started_at is not None:
        cod_rows = db.query(CandidateCodingProblem).filter(
            CandidateCodingProblem.candidate_id == candidate.id,
        ).all()
        expected = int(session.coding_target_count or enabled_map["coding"].get("question_count", 3))
        if len(cod_rows) != expected:
            violations.append(f"[{stage}] coding count={len(cod_rows)} != frozen={expected}")
        if len({r.problem_id for r in cod_rows}) != len(cod_rows):
            violations.append(f"[{stage}] coding contains duplicate problem IDs")

    if violations:
        existing = []
        if session.invariant_violations_json:
            try:
                existing = json.loads(session.invariant_violations_json)
            except json.JSONDecodeError:
                existing = []
        merged = existing + [v for v in violations if v not in existing]
        session.invariant_violations_json = json.dumps(merged)
        db.commit()
        logger.warning("Exam invariant violations for candidate id=%s: %s", candidate.id, violations)
    return violations


def lock_and_advance_section(
    db: Session,
    candidate: Candidate,
    session: ExamSession,
    section_key: str,
    now: datetime | None = None,
) -> str:
    """Idempotently lock `section_key`, trigger grading of saved answers, and return next_url."""
    now = now or _utc_now()
    if section_key == "aptitude":
        if session.aptitude_submitted_at is None:
            from app.services.grader import grade_aptitude_session
            grade_aptitude_session(db, candidate, session)
        next_url = get_next_section_url(db, candidate, session, "aptitude")
    elif section_key == "theory":
        if session.theory_submitted_at is None:
            from app.services.job_queue import enqueue_job
            from app.services.theory_grader import recompute_session_theory_totals
            session.theory_submitted_at = now
            session.theory_grading_status = "pending"
            answers = db.query(CandidateTheoryAnswer).filter(CandidateTheoryAnswer.candidate_id == candidate.id).all()
            for ans in answers:
                if ans.submitted_at is None:
                    ans.submitted_at = now
            recompute_session_theory_totals(db, candidate.id)
            db.commit()
            enqueue_job(
                db,
                "grade_theory",
                "app.services.theory_grader.grade_candidate_theory_background",
                candidate.id,
                candidate.id,
            )
        next_url = get_next_section_url(db, candidate, session, "theory")
    elif section_key == "technical_mcq":
        if session.mcq_submitted_at is None:
            from app.services.grader import grade_mcq_session
            grade_mcq_session(db, candidate, session)
        next_url = get_next_section_url(db, candidate, session, "technical_mcq")
    elif section_key == "coding":
        if session.coding_submitted_at is None:
            from app.services.job_queue import enqueue_job
            session.coding_submitted_at = now
            candidate.exam_status = "COMPLETED"
            db.commit()
            enqueue_job(
                db,
                "skill_report",
                "app.services.skill_gap.generate_skill_report_background",
                candidate.id,
                candidate.id,
            )
        next_url = "/complete"
    else:
        next_url = "/complete"

    check_invariants(db, candidate, session, stage="lock")
    return next_url


def enforce_section_guard(
    db: Session,
    candidate: Candidate,
    session: ExamSession,
    section_key: str,
    *,
    write: bool,
) -> dict[str, Any]:
    """Enforce server-side deadline & lock state on a timed section endpoint.

    - If locked or past deadline+grace:
      - write=True: logs `late_attempt`, locks & advances section, raises SectionExpiredError (HTTP 409).
      - write=False: locks & advances section if expired, returns expired=True & next_url.
    """
    started, deadline, submitted = get_section_timing(db, candidate, session, section_key)
    now = _utc_now()
    grace_sec = int(get_runtime_setting(db, "section_grace_seconds", 0) or 0)
    grace = timedelta(seconds=max(0, grace_sec))

    is_locked = submitted is not None
    is_expired = (deadline is not None) and (now > (deadline + grace))

    if is_locked or is_expired:
        if write:
            db.add(
                TabSwitchEvent(
                    candidate_id=candidate.id,
                    round_name=section_key,
                    event_type="late_attempt",
                    details=f"Rejected late write to {section_key} at {now.isoformat()} (deadline={deadline.isoformat() if deadline else 'locked'})",
                )
            )
            db.commit()
            next_url = lock_and_advance_section(db, candidate, session, section_key, now=now)
            raise SectionExpiredError(section_key=section_key, next_url=next_url)

        next_url = lock_and_advance_section(db, candidate, session, section_key, now=now)
        return {"expired": True, "remaining_seconds": 0, "next_url": next_url, "deadline_at": deadline}

    rem = max(0, int((deadline - now).total_seconds())) if deadline is not None else 0
    return {"expired": False, "remaining_seconds": rem, "next_url": None, "deadline_at": deadline}


def sweep_expired_sections(db: Session) -> int:
    """Lock and advance any open timed sections whose server deadline + grace has passed."""
    now = _utc_now()
    grace_sec = int(get_runtime_setting(db, "section_grace_seconds", 0) or 0)
    grace = timedelta(seconds=max(0, grace_sec))
    locked_count = 0

    sessions = db.query(ExamSession).all()
    for sess in sessions:
        cand = db.query(Candidate).filter(Candidate.id == sess.candidate_id).first()
        if not cand or cand.exam_status == "COMPLETED":
            continue
        for sec_key in ("aptitude", "theory", "technical_mcq", "coding"):
            started, deadline, submitted = get_section_timing(db, cand, sess, sec_key)
            if started is not None and submitted is None and deadline is not None:
                if now > (deadline + grace):
                    lock_and_advance_section(db, cand, sess, sec_key, now=now)
                    locked_count += 1
                    break
    return locked_count


_sweeper_started = False


def start_section_sweeper() -> None:
    """Start daemon background thread sweeping expired sections every `section_sweeper_interval_seconds`."""
    global _sweeper_started
    if _sweeper_started:
        return
    _sweeper_started = True

    def _loop() -> None:
        while True:
            interval = 30
            try:
                with SessionLocal() as db:
                    interval = max(5, int(get_runtime_setting(db, "section_sweeper_interval_seconds", 30) or 30))
                    sweep_expired_sections(db)
            except Exception as exc:
                logger.warning("Section sweeper iteration failed: %s", exc)
            time.sleep(interval)

    t = threading.Thread(target=_loop, name="section-sweeper", daemon=True)
    t.start()
