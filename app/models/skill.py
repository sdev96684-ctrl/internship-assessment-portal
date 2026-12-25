"""Skill taxonomy model per internship track."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class SkillTaxonomy(Base):
    """Editable list of skills belonging to each internship track."""

    __tablename__ = "skill_taxonomy"
    __table_args__ = (UniqueConstraint("track", "skill_name", name="uq_track_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    track: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    skill_name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(250), default="", nullable=False)
    is_core: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
