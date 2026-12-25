"""Skill gap analysis report model."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class SkillReport(Base):
    """Stores deterministic per-skill scores, resume comparison signals, and AI narrative for HR."""

    __tablename__ = "skill_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    track: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    skill_scores_json: Mapped[str] = mapped_column(Text, nullable=False)
    resume_signals_json: Mapped[str] = mapped_column(Text, nullable=False)
    narrative_json: Mapped[str] = mapped_column(Text, nullable=False)

    report_version: Mapped[str] = mapped_column(String(20), default="1.0", nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), default="deterministic-template", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
