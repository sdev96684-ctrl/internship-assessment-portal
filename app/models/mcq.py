"""MCQ question bank and per-candidate assigned MCQ models."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class MCQQuestion(Base):
    """Curated or resume-generated multiple-choice question."""

    __tablename__ = "mcq_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    track: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    topic: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    primary_skill: Mapped[str | None] = mapped_column(String(80), index=True, nullable=True)
    secondary_skill: Mapped[str | None] = mapped_column(String(80), nullable=True)
    difficulty_level: Mapped[int] = mapped_column(Integer, default=3, nullable=False)  # 1..5
    source_type: Mapped[str] = mapped_column(String(20), default="bank", nullable=False)  # "bank" or "resume"
    section_type: Mapped[str] = mapped_column(String(30), default="technical_mcq", index=True, nullable=False)
    category: Mapped[str | None] = mapped_column(String(60), index=True, nullable=True)
    tracks_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=True, index=True
    )

    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON list of 4 strings
    correct_index: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..3
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    review_status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)  # pending | approved | retired
    source_fact: Mapped[str | None] = mapped_column(String(80), nullable=True)
    guard_status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)  # pending | passed | failed
    guard_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    needs_admin_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    times_served: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    times_correct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quality_flag: Mapped[str | None] = mapped_column(String(60), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CandidateMCQ(Base):
    """Stores the shuffled MCQ instance assigned to a specific candidate."""

    __tablename__ = "candidate_mcqs"
    __table_args__ = (UniqueConstraint("candidate_id", "question_id", name="uq_candidate_mcq_question"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("mcq_questions.id", ondelete="CASCADE"), nullable=False
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..N

    # Shuffled options and mapped correct_index for this candidate only
    shuffled_options_json: Mapped[str] = mapped_column(Text, nullable=False)
    correct_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "bank" or "resume"
    section_type: Mapped[str] = mapped_column(String(30), default="technical_mcq", index=True, nullable=False)

    selected_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stage_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active_view_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    answer_change_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class GenerationAttempt(Base):
    """Permanent log of every LLM resume-question generation attempt for admin visibility."""

    __tablename__ = "generation_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_strategy: Mapped[str] = mapped_column(String(40), default="batched_projects", nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_output_length: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    raw_output_preview: Mapped[str] = mapped_column(Text, default="", nullable=False)
    parse_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rejected_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
