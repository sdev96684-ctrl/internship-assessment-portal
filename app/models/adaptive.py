"""Adaptive examination state and admin-only audit log models."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class CandidateSkillState(Base):
    """Tracks a candidate's running ability level (1-5) and mistakes per skill during an adaptive exam."""

    __tablename__ = "candidate_skill_states"
    __table_args__ = (UniqueConstraint("candidate_id", "skill_name", name="uq_cand_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    skill_name: Mapped[str] = mapped_column(String(80), nullable=False)
    current_level: Mapped[int] = mapped_column(Integer, default=3, nullable=False)  # 1..5
    wrong_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    questions_asked: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_weak: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class AdaptiveAuditLog(Base):
    """Admin-only audit trail explaining every adaptive question selection and level transition."""

    __tablename__ = "adaptive_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    question_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("mcq_questions.id", ondelete="CASCADE"), nullable=False
    )
    skill_name: Mapped[str] = mapped_column(String(80), nullable=False)
    difficulty_level: Mapped[int] = mapped_column(Integer, nullable=False)
    was_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    level_before: Mapped[int] = mapped_column(Integer, nullable=False)
    level_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
