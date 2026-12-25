"""Background job tracking model for Redis/RQ and local worker execution."""

from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class BackgroundJob(Base):
    """Persists queue status, retries, and errors for background LLM/report tasks."""

    __tablename__ = "background_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    rq_job_id: Mapped[str | None] = mapped_column(String(80), index=True, nullable=True)
    job_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)  # resume_parse, mcq_generate, skill_report
    candidate_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=True
    )
    queue_backend: Mapped[str] = mapped_column(String(20), default="inline", nullable=False)  # redis_rq | inline
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True, nullable=False)  # QUEUED | RUNNING | SUCCEEDED | FAILED
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
