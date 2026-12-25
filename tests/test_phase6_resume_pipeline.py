"""Tests for Phase 6: OCR fallback, chunked resume parsing, confidence scoring, and manual correction."""

import json
import fitz

from app.database import SessionLocal
from app.models import Candidate
from app.schemas.resume import EducationItem, ParsedResume, ProjectItem
from app.services.resume_parser import (
    chunk_resume_text,
    compute_resume_confidence,
    extract_resume_text_with_meta,
    parse_resume_with_llm,
)
from tests.conftest import get_csrf_headers


def test_chunk_resume_text_and_merge_preserves_late_projects():
    """Verify long resumes > 12,000 chars are chunked and late-appearing projects are preserved."""
    filler = ("Experience with backend APIs and SQL databases.\n" * 320)
    long_resume = filler + "\nFinal Project: Distributed Cache Engine using Python and Redis."
    assert len(long_resume) > 12000

    chunks = chunk_resume_text(long_resume, chunk_size=3500, overlap=200)
    assert len(chunks) >= 4
    assert "Distributed Cache Engine" in chunks[-1]

    class ChunkedMockLLM:
        def __init__(self):
            self.call_idx = 0

        def generate_json(self, prompt, system=None):
            self.call_idx += 1
            if "Distributed Cache Engine" in prompt:
                return {
                    "skills": ["Redis", "Python"],
                    "projects": [
                        {
                            "name": "Distributed Cache Engine",
                            "description": "Built distributed LRU cache",
                            "technologies_used": ["Python", "Redis"],
                            "candidate_role": "Author",
                        }
                    ],
                    "education": [],
                }
            return {
                "skills": ["SQL"],
                "projects": [],
                "education": [{"degree": "B.Tech CS", "institution": "NIT", "year": "2026"}],
            }

    parsed, status = parse_resume_with_llm(long_resume, client=ChunkedMockLLM())
    assert status == "READY"
    assert parsed is not None
    assert any(p.name == "Distributed Cache Engine" for p in parsed.projects)
    assert set(parsed.skills) == {"SQL", "Redis", "Python"}


def test_compute_resume_confidence_flags_hallucinations():
    """Verify confidence is high when grounded in raw text and low when hallucinated."""
    raw = "Skills: Python, SQL. Project: Invoice Parser using FastAPI. B.Tech at NIT 2026."
    grounded = ParsedResume(
        skills=["Python", "SQL"],
        projects=[ProjectItem(name="Invoice Parser", description="Parses PDFs", technologies_used=["FastAPI"])],
        education=[EducationItem(degree="B.Tech", institution="NIT", year="2026")],
    )
    conf_ok = compute_resume_confidence(grounded, raw)
    assert conf_ok["overall"] >= 0.9
    assert conf_ok["needs_review"] is False

    hallucinated = ParsedResume(
        skills=["Rust", "Haskell", "Kubernetes"],
        projects=[ProjectItem(name="Quantum Compiler", description="Built compiler", technologies_used=["LLVM"])],
        education=[EducationItem(degree="PhD", institution="MIT", year="2020")],
    )
    conf_bad = compute_resume_confidence(hallucinated, raw)
    assert conf_bad["overall"] < 0.60
    assert conf_bad["needs_review"] is True


def test_ocr_fallback_triggered_for_image_only_pdf(tmp_path, monkeypatch):
    """Verify scanned/empty-text PDF triggers _ocr_pdf_document and sets used_ocr=True."""
    pdf_path = tmp_path / "scanned.pdf"
    doc = fitz.open()
    doc.new_page()  # blank page with 0 extractable text
    doc.save(pdf_path)
    doc.close()

    monkeypatch.setattr(
        "app.services.resume_parser._ocr_pdf_document",
        lambda _doc: "OCR Extracted: Python, FastAPI, Project: Smart Tracker",
    )
    text, used_ocr = extract_resume_text_with_meta(pdf_path)
    assert used_ocr is True
    assert "Smart Tracker" in text


def test_candidate_and_admin_manual_resume_correction_records_flag(client):
    """Verify candidate /resume/review saves corrections and records resume_corrected=True."""
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="Review User",
            email="rev@example.com",
            phone="9999999999",
            college="NIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.5",
            consent_given=True,
            resume_status="FALLBACK",
            resume_needs_review=True,
            session_token="tok_rev_1",
        )
        db.add(cand)
        db.commit()
        cid = cand.id
    finally:
        db.close()

    client.cookies.set("candidate_session", "tok_rev_1")
    headers = get_csrf_headers(client)
    projects_payload = json.dumps(
        [{"name": "Sales Dashboard", "description": "Built KPI dashboard", "technologies_used": ["Python", "Pandas"], "candidate_role": "Developer"}]
    )
    r_post = client.post(
        "/resume/review",
        data={"skills_csv": "Python, Pandas, SQL", "projects_json": projects_payload},
        headers=headers,
        follow_redirects=False,
    )
    assert r_post.status_code == 303

    db = SessionLocal()
    try:
        updated = db.query(Candidate).filter(Candidate.id == cid).first()
        assert updated.resume_corrected is True
        assert updated.resume_needs_review is False
        assert updated.resume_status == "READY"
        assert "Sales Dashboard" in (updated.parsed_resume_json or "")
    finally:
        db.close()
