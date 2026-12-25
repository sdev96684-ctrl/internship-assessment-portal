"""Human reviewer rubric feedback model for coding and overall evaluation."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class ReviewerFeedback(Base):
    """Stores human reviewer rubric scores (1-5) and comments separate from automatic scores."""

    __tablename__ = "reviewer_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    reviewer_username: Mapped[str] = mapped_column(String(80), nullable=False)
    correctness_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    readability_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    approach_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..5
    comments: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
