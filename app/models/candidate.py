"""Candidate database model."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class Candidate(Base):
    """Represents an internship applicant and their onboarding/assessment state."""

    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    college: Mapped[str] = mapped_column(String(200), nullable=False)
    degree: Mapped[str] = mapped_column(String(100), nullable=False)
    graduation_year: Mapped[int] = mapped_column(Integer, nullable=False)
    cgpa_or_percentage: Mapped[str] = mapped_column(String(30), nullable=False)

    # Privacy and data retention consent
    consent_given: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    # Resume and tech stack (Step 2)
    resume_original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resume_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resume_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tech_stack: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array string
    resume_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)
    parsed_resume_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_confidence_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    resume_needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resume_corrected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Track selection (Step 3)
    track: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Assessment lifecycle and admin review status
    exam_status: Mapped[str] = mapped_column(String(30), default="REGISTERED", nullable=False)
    mcq_generation_report_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    admin_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)
    extra_time_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Server-issued session token stored in an HttpOnly cookie
    session_token: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    session_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
