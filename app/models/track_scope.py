"""Track scope configuration model defining allowed topics, forbidden items, and shares."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class TrackScope(Base):
    """Admin-editable scope and blueprint rules for each internship track."""

    __tablename__ = "track_scopes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    track: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    allowed_topics_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    topic_shares_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    forbidden_topics_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    forbidden_libraries_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    allowed_libraries_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    coding_rules_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    mcq_count: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    coding_count: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
