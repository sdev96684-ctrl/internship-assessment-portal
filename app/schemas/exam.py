"""Candidate-safe Pydantic schemas for the MCQ exam engine."""

from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.mcq import CandidateMCQView


class MCQAnswerInput(BaseModel):
    """Payload sent by the browser when a candidate selects an MCQ option."""

    assignment_id: int = Field(..., gt=0)
    selected_index: int = Field(..., ge=0, le=3)
    is_auto_advance: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)
    seq: int | None = Field(default=None, ge=0)


class AnswerSaveResponse(BaseModel):
    """Minimal acknowledgement; never reveals whether the answer is right or wrong."""

    status: Literal["saved"] = "saved"
    assignment_id: int
    selected_index: int | None = None
    saved_at: str | None = None
    idempotency_key: str | None = None
    seq: int | None = None


class ExamStateResponse(BaseModel):
    """Candidate-safe MCQ exam state including server-computed remaining seconds."""

    remaining_seconds: int
    total_questions: int
    exam_mode: str = "multistage_adaptive"
    current_stage: int = 1
    total_stages: int = 1
    questions: list[CandidateMCQView]


class MarkReviewInput(BaseModel):
    """Payload to toggle mark-for-review flag on an active-stage MCQ."""

    assignment_id: int = Field(..., gt=0)
    marked_for_review: bool


class QuestionViewTimeInput(BaseModel):
    """Payload to accumulate focused viewing time on a candidate MCQ (admin-only)."""

    assignment_id: int = Field(..., gt=0)
    view_delta_ms: int = Field(..., ge=0, le=300000)


class LockStageResponse(BaseModel):
    """Result of locking the current MCQ stage (advances stage or completes Round 1)."""

    status: Literal["stage_locked", "submitted"]
    completed: bool
    current_stage: int
    total_stages: int
    next_url: str | None = None


class MCQSubmitResponse(BaseModel):
    """Confirmation returned after MCQ submission; never includes scores."""

    status: Literal["submitted"] = "submitted"
    next_url: str


class ProctorEventInput(BaseModel):
    """Payload for logging privacy-respecting integrity signals."""

    round_name: Literal["mcq", "coding"]
    event_type: Literal[
        "focus_lost",
        "visibility_hidden",
        "window_blur",
        "fullscreen_exit",
        "copy_paste_attempt",
        "copy_attempt",
        "cut_attempt",
        "paste_blocked",
        "screenshot_attempt",
        "print_attempt",
        "contextmenu_attempt",
        "devtools_shortcut",
    ]
    duration_ms: int | None = Field(default=None, ge=0, le=3600000)
    visibility_state: str | None = Field(default=None, max_length=32)
    has_focus: bool | None = None
    page_path: str | None = Field(default=None, max_length=120)
    section: str | None = Field(default=None, max_length=60)
    focused_element: str | None = Field(default=None, max_length=120)
    recent_ui_action: str | None = Field(default=None, max_length=120)
    key_combo: str | None = Field(default=None, max_length=80)
    popup_shown: bool = False
    attempt_total: int | None = Field(default=None, ge=1, le=10000)
    is_suppressed: bool = False
    details: str | None = Field(default=None, max_length=250)
