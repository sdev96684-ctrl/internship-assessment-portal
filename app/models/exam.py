"""Exam session timing, server-only grading totals, and proctoring event models."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class ExamSession(Base):
    """Tracks a candidate's server-enforced timers and server-computed scores."""

    __tablename__ = "exam_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )

    # Frozen section blueprint at exam start
    section_blueprint_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Section: Aptitude (bank-only MCQ)
    aptitude_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    aptitude_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    aptitude_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    aptitude_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    aptitude_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    aptitude_target_count: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    aptitude_time_limit_minutes: Mapped[int] = mapped_column(Integer, default=7, nullable=False)

    # Section: Theory (written, LLM-evaluated)
    theory_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    theory_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    theory_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    theory_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    theory_max_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    theory_target_count: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    theory_time_limit_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    theory_grading_status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)

    # Round 1: MCQ timing (server-enforced)
    mcq_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mcq_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mcq_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Round 1: Server-only scores (NEVER serialized to candidate APIs)
    mcq_resume_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_resume_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_bank_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_bank_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_total_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_total_questions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_target_count: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    mcq_time_limit_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    exam_mode: Mapped[str] = mapped_column(String(30), default="multistage_adaptive", nullable=False)
    current_mcq_stage: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    total_mcq_stages: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    mcq_weighted_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mcq_weighted_max: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_ability_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    weak_topics_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Round 2: Coding timing & score (populated in Phase 5)
    coding_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coding_deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coding_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    coding_target_count: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    coding_time_limit_minutes: Mapped[int] = mapped_column(Integer, default=40, nullable=False)
    coding_score_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    last_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    invariant_violations_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class TabSwitchEvent(Base):
    """Records tab switches and window blur events during the assessment."""

    __tablename__ = "tab_switch_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    round_name: Mapped[str] = mapped_column(String(20), nullable=False)  # "mcq" or "coding"
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    details: Mapped[str | None] = mapped_column(String(250), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_meta_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_suppressed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
