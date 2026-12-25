"""Database models for the take-home Practical round (tasks, invites, submissions, reviews)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class PracticalTask(Base):
    """Defines a track-scoped take-home practical assignment."""

    __tablename__ = "practical_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    track: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    brief_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    requirements_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    deliverables_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    rubric_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    pdf_asset_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class PracticalInvite(Base):
    """Tracks an expiring tokenised invite for a candidate's practical round."""

    __tablename__ = "practical_invites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practical_tasks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="invited", index=True, nullable=False
    )  # invited, in_progress, submitted, reviewed, expired, revoked
    invited_by: Mapped[str] = mapped_column(String(100), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class PracticalSubmission(Base):
    """Versioned submission for a practical invite."""

    __tablename__ = "practical_submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    invite_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practical_invites.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    files_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    links_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PracticalReview(Base):
    """Admin/mentor rubric evaluation for a candidate's practical submission."""

    __tablename__ = "practical_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    reviewer: Mapped[str] = mapped_column(String(100), nullable=False)
    rubric_scores_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    deliverables_check_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    total_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    verdict: Mapped[str] = mapped_column(String(20), nullable=False, default="hold")  # pass, hold, fail
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
