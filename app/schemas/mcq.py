"""Pydantic schemas for MCQ generation, validation, and candidate/admin views."""

from typing import Literal
from pydantic import BaseModel, Field, field_validator


class GeneratedMCQ(BaseModel):
    """Schema for validating an MCQ produced by the LLM or loaded from seed JSON."""

    question_text: str = Field(..., min_length=15, max_length=1000)
    options: list[str] = Field(..., min_length=4, max_length=4)
    correct_index: int = Field(..., ge=0, le=3)
    topic: str = Field(default="resume_project", min_length=2, max_length=80)
    difficulty: Literal["easy", "medium"] = "medium"
    primary_skill: str = Field(default="Python", min_length=2, max_length=80)
    secondary_skill: str | None = Field(default=None, max_length=80)
    difficulty_level: int = Field(default=3, ge=1, le=5)
    explanation: str = Field(default="", max_length=1000)
    tested_skill: str = Field(default="", max_length=80)
    tested_topic: str = Field(default="", max_length=80)
    resume_detail_used: str = Field(default="", max_length=200)

    @field_validator("question_text", "topic", "explanation", "tested_skill", "tested_topic", "resume_detail_used", mode="before")
    @classmethod
    def strip_strings(cls, value: object) -> str:
        return str(value).strip() if value is not None else ""

    @field_validator("options", mode="before")
    @classmethod
    def validate_distinct_options(cls, value: object) -> list[str]:
        if not isinstance(value, list) or len(value) != 4:
            raise ValueError("Exactly 4 options are required.")
        cleaned = [str(opt).strip() for opt in value]
        if any(not opt for opt in cleaned):
            raise ValueError("All 4 options must be non-empty.")
        normalized = [opt.lower() for opt in cleaned]
        if len(set(normalized)) != 4:
            raise ValueError("All 4 options must be distinct.")
        return cleaned


class VerificationResult(BaseModel):
    """Schema for the independent second-pass LLM verification."""

    selected_index: int = Field(..., ge=0, le=3)
    is_ambiguous: bool = False
    supported_by_reference: bool = True
    reasoning: str = Field(default="", max_length=500)


class CandidateMCQView(BaseModel):
    """Candidate-safe MCQ representation: NEVER includes correct_index or explanation."""

    assignment_id: int
    order_index: int
    stage_number: int = 1
    question_text: str
    options: list[str]
    selected_index: int | None = None
    marked_for_review: bool = False


class AdminMCQView(BaseModel):
    """Admin-only MCQ representation including answer key and source."""

    id: int
    track: str
    topic: str
    difficulty: str
    primary_skill: str | None = None
    secondary_skill: str | None = None
    difficulty_level: int = 3
    source_type: str
    question_text: str
    options: list[str]
    correct_index: int
    explanation: str
    is_active: bool
