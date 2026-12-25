"""Coding problem bank and per-candidate coding submission models."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class CodingProblem(Base):
    """Curated coding problem with visible sample cases and hidden evaluation cases."""

    __tablename__ = "coding_problems"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    track: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="coding", nullable=False)  # coding, data_analysis, ml_ai
    problem_type: Mapped[str] = mapped_column(String(20), default="python", nullable=False)  # python | sql | csharp | apex
    slot: Mapped[str] = mapped_column(String(20), default="track_code", index=True, nullable=False)  # sql | track_code
    language: Mapped[str] = mapped_column(String(30), default="python", nullable=False)  # sqlite_sql | python | csharp | apex
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    datasets_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # SQL sample/hidden_a/hidden_b or data files
    rubric_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # Static-review rubric (Apex)
    concept_tags_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # Multi-tag list for cross-section dedup
    concept_tag: Mapped[str] = mapped_column(String(60), index=True, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), default="medium", nullable=False)
    primary_skill: Mapped[str | None] = mapped_column(String(80), index=True, nullable=True)
    secondary_skill: Mapped[str | None] = mapped_column(String(80), nullable=True)
    difficulty_level: Mapped[int] = mapped_column(Integer, default=3, nullable=False)  # 1..5

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    input_format: Mapped[str] = mapped_column(Text, nullable=False)
    output_format: Mapped[str] = mapped_column(Text, nullable=False)
    constraints: Mapped[str] = mapped_column(Text, nullable=False)
    starter_code: Mapped[str] = mapped_column(Text, nullable=False)
    reference_solution: Mapped[str] = mapped_column(Text, default="", nullable=False)  # Admin-only
    approach_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)  # Admin-only

    sample_cases_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON list of {input, output}
    hidden_cases_json: Mapped[str] = mapped_column(Text, nullable=False)  # JSON list of {input, output}

    time_limit_seconds: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    memory_limit_mb: Mapped[int] = mapped_column(Integer, default=256, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    review_status: Mapped[str] = mapped_column(String(20), default="approved", index=True, nullable=False)  # pending | approved | retired
    guard_status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)  # pending | passed | failed
    guard_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CandidateCodingProblem(Base):
    """Tracks a coding problem assigned to a candidate and their hidden-test evaluation."""

    __tablename__ = "candidate_coding_problems"
    __table_args__ = (UniqueConstraint("candidate_id", "problem_id", name="uq_candidate_coding_problem"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("coding_problems.id", ondelete="CASCADE"), nullable=False
    )
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    slot: Mapped[str | None] = mapped_column(String(20), nullable=True)  # sql | track_code
    static_review_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # Admin-only static review breakdown (Apex)

    submitted_code: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_submitted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Server-only evaluation metrics (NEVER returned to candidate APIs)
    hidden_passed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hidden_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    score_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    test_results_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # Admin-only per-test breakdown
    last_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CodeSnapshot(Base):
    """Admin-only meaningful code revision snapshots for a candidate coding assignment."""

    __tablename__ = "code_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    assignment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidate_coding_problems.id", ondelete="CASCADE"), index=True, nullable=False
    )
    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("coding_problems.id", ondelete="CASCADE"), nullable=False
    )
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger: Mapped[str] = mapped_column(String(30), nullable=False)
    code_compressed: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_added: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_removed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    statements_added: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    statements_removed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    seconds_since_open: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    seconds_since_prev: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sample_result_summary: Mapped[str | None] = mapped_column(String(250), nullable=True)
    flag_large_insert: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_whole_solution_appeared: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_no_intermediate_steps: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    flag_starter_unchanged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CodingRunLog(Base):
    """Admin-only log of every Run and Submit click for a candidate coding assignment."""

    __tablename__ = "coding_run_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    candidate_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidates.id", ondelete="CASCADE"), index=True, nullable=False
    )
    assignment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("candidate_coding_problems.id", ondelete="CASCADE"), index=True, nullable=False
    )
    problem_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("coding_problems.id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "run" | "submit"
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    changed_since_prev: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    passed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    execution_time_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
