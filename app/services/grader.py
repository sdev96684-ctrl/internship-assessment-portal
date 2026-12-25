"""Server-side grading and deadline enforcement for the MCQ round."""

import json
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.models.adaptive import CandidateSkillState
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.question_quality import update_question_statistics


def _ensure_utc(dt: datetime) -> datetime:
    """Normalize naive SQLite datetimes to UTC for safe comparison."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def get_remaining_seconds(deadline_at: datetime | None, now: datetime | None = None) -> int:
    """Return non-negative integer seconds remaining until `deadline_at`."""
    if deadline_at is None:
        return 0
    current = now or datetime.now(timezone.utc)
    delta = (_ensure_utc(deadline_at) - _ensure_utc(current)).total_seconds()
    return max(0, int(delta))


def is_deadline_expired(deadline_at: datetime | None, now: datetime | None = None) -> bool:
    """Return True if the server deadline has passed."""
    if deadline_at is None:
        return True
    current = now or datetime.now(timezone.utc)
    return _ensure_utc(current) > _ensure_utc(deadline_at)


def grade_mcq_session(db: Session, candidate: Candidate, session: ExamSession) -> ExamSession:
    """
    Grade all CandidateMCQ answers on the server, split into resume-based and
    standard-bank totals, and lock the MCQ round. Safe to call idempotently.
    """
    if session.mcq_submitted_at is not None:
        return session

    assignments = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "technical_mcq")
        .all()
    )

    resume_score = 0
    resume_total = 0
    bank_score = 0
    bank_total = 0
    weighted_score = 0
    weighted_max = 0

    q_levels = {
        q.id: q.difficulty_level
        for q in db.query(MCQQuestion).filter(MCQQuestion.id.in_([a.question_id for a in assignments])).all()
    } if assignments else {}

    for item in assignments:
        is_right = (
            item.selected_index is not None
            and item.selected_index == item.correct_index
        )
        item.is_correct = is_right
        weight = q_levels.get(item.question_id, 3)
        weighted_max += weight
        if is_right:
            weighted_score += weight

        if item.source_type in ("resume", "resume_fallback"):
            resume_total += 1
            if is_right:
                resume_score += 1
        else:
            bank_total += 1
            if is_right:
                bank_score += 1

    skill_states = (
        db.query(CandidateSkillState)
        .filter(CandidateSkillState.candidate_id == candidate.id)
        .all()
    )
    ability_map = {s.skill_name: s.current_level for s in skill_states}
    weak_topics = [s.skill_name for s in skill_states if s.is_weak]

    session.mcq_resume_score = resume_score
    session.mcq_resume_total = resume_total
    session.mcq_bank_score = bank_score
    session.mcq_bank_total = bank_total
    session.mcq_total_score = resume_score + bank_score
    session.mcq_total_questions = len(assignments)
    session.mcq_weighted_score = weighted_score
    session.mcq_weighted_max = weighted_max
    session.estimated_ability_json = json.dumps(ability_map)
    session.weak_topics_json = json.dumps(weak_topics)
    session.mcq_submitted_at = datetime.now(timezone.utc)

    candidate.exam_status = "CODING_READY"
    db.commit()
    update_question_statistics(db, question_ids=[item.question_id for item in assignments])
    db.refresh(session)
    return session


def grade_aptitude_session(db: Session, candidate: Candidate, session: ExamSession) -> ExamSession:
    """Grade all bank-only Aptitude MCQs on the server and lock the Aptitude section."""
    if session.aptitude_submitted_at is not None:
        return session

    assignments = (
        db.query(CandidateMCQ)
        .filter(CandidateMCQ.candidate_id == candidate.id, CandidateMCQ.section_type == "aptitude")
        .all()
    )
    score = 0
    total = len(assignments)
    for item in assignments:
        is_right = item.selected_index is not None and item.selected_index == item.correct_index
        item.is_correct = is_right
        if is_right:
            score += 1

    session.aptitude_score = score
    session.aptitude_total = total
    session.aptitude_submitted_at = datetime.now(timezone.utc)
    db.commit()
    update_question_statistics(db, question_ids=[item.question_id for item in assignments])
    db.refresh(session)
    return session
