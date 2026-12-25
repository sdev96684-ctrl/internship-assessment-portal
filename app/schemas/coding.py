"""Candidate-safe Pydantic schemas for Round 2 Coding Assessment."""

from typing import Literal
from pydantic import BaseModel, Field


class SampleCaseView(BaseModel):
    """Visible sample test case shown to the candidate."""

    input: str
    output: str


class CandidateCodingProblemView(BaseModel):
    """Candidate-safe problem view: NEVER includes hidden_cases or score_percent."""

    assignment_id: int
    order_index: int
    problem_type: str = "python"
    title: str
    summary: str = ""
    statement: str
    input_format: str
    output_format: str
    constraints: str
    starter_code: str
    sample_cases: list[SampleCaseView]
    time_limit_seconds: int
    memory_limit_mb: int
    submitted_code: str
    is_submitted: bool
    status: Literal["not_started", "in_progress", "submitted"] = "not_started"


class CodingStateResponse(BaseModel):
    """Full candidate-safe coding round state with server remaining seconds."""

    remaining_seconds: int
    problems: list[CandidateCodingProblemView]


class CodeRunRequest(BaseModel):
    """Payload for Run (sample cases) or Submit (hidden cases)."""

    assignment_id: int = Field(..., gt=0)
    code: str = Field(..., min_length=1, max_length=50000)


class SampleRunResult(BaseModel):
    """Output for a single visible sample test case."""

    case_index: int
    passed: bool
    expected_output: str
    actual_output: str
    error: str = ""


class CodeRunResponse(BaseModel):
    """Response for the Run button (sample cases only)."""

    status: str
    results: list[SampleRunResult]


class CodeSubmitResponse(BaseModel):
    """Response for problem Submit: returns ONLY 'Submitted', never hidden scores."""

    status: Literal["Submitted"] = "Submitted"
    assignment_id: int


class CodingFinishResponse(BaseModel):
    """Response for finishing Round 2."""

    status: Literal["completed"] = "completed"
    next_url: str = "/complete"


class CodeSnapshotInput(BaseModel):
    """Payload for recording meaningful coding snapshots (write-only for candidates)."""

    assignment_id: int = Field(..., gt=0)
    code: str = Field(..., max_length=50000)
    trigger: Literal["idle", "run", "submit", "switch_problem", "time_end", "large_insert"]
    seconds_since_open: int = Field(default=0, ge=0, le=86400)
    sample_result_summary: str | None = Field(default=None, max_length=250)
    large_insert: bool = False
