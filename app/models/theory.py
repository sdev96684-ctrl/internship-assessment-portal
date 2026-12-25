"""Theory question bank and candidate written answer models."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class TheoryQuestion(Base):
    """Curated written theory question with rubric key points and model answer."""

    __tablename__ = "theory_questions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    track: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    topic: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    skill: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    model_answer: Mapped[str] = mapped_column(Text, nullable=False)
    # JSON list of {"text": str, "weight": float, "synonyms": list[str]}
    key_points_json: Mapped[str] = mapped_column(Text, nullable=False)
    # JSON list of misconception strings
    common_misconceptions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    difficulty_level: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    answer_type: Mapped[str] = mapped_column(String(20), default="text", nullable=False)
    max_chars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_scored: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    review_status: Mapped[str] = mapped_column(String(20), default="approved", index=True, nullable=False)
    guard_status: Mapped[str] = mapped_column(String(20), default="passed", index=True, nullable=False)
    times_served: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CandidateTheoryAnswer(Base):
    """Stores a candidate's written theory response and dual-pass LLM rubric grading."""

    __tablename__ = "candidate_theory_answers"
    __table_args__ = (UniqueConstraint("candidate_id", "question_id", name="uq_candidate_theory_question"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("theory_questions.id", ondelete="CASCADE"), nullable=False
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)

    answer_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Grading state: pending | graded | needs_review | failed
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True, nullable=False)
    pass1_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    pass2_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    pass1_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    pass2_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_score: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)
    key_point_results_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    flags_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    grading_duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # HR override (takes precedence over final_score when set)
    override_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    override_by: Mapped[str | None] = mapped_column(String(60), nullable=True)
    override_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
