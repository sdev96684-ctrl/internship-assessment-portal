"""Unit tests for chunked resume-MCQ generation."""

from __future__ import annotations

from app.schemas.resume import ProjectItem
from app.services.mcq_generator import build_resume_chunks


def test_build_resume_chunks_splits_counts_projects_and_rotates_angles() -> None:
    projs = [
        ProjectItem(name="P1", description="First project", technologies_used=["Python"]),
        ProjectItem(name="P2", description="Second project", technologies_used=["FastAPI"]),
    ]
    angles = ["a1", "a2", "a3", "a4", "a5", "a6", "a7", "a8"]
    chunks = build_resume_chunks(projs, total_count=8, chunk_size=3, angles=angles)
    assert [c["count"] for c in chunks] == [3, 3, 2]
    assert [c["projects"][0].name for c in chunks] == ["P1", "P2", "P1"]
    flat_angles = [a for c in chunks for a in c["angles"]]
    assert flat_angles == angles


def test_build_resume_chunks_handles_empty_or_zero() -> None:
    assert build_resume_chunks([], total_count=6, chunk_size=3) == []
    p = [ProjectItem(name="Only", description="Single", technologies_used=["C#"])]
    assert build_resume_chunks(p, total_count=0, chunk_size=3) == []
