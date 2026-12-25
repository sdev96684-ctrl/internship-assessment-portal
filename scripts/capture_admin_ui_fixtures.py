"""Phase 0/4 fixture generator & Playwright screenshot capture for /admin/candidates/<id>.

Creates isolated temporary DB fixtures covering all tracks, generation states,
theory states, coding states, edge cases (long name, 60 skills, missing resume,
zero-evidence skill, special-char XSS escaping), and captures full-page
screenshots at 1440px and 1024px widths.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

TMP_DB = Path(tempfile.gettempdir()) / f"ui_fixtures_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DB.as_posix()}"
os.environ["RETENTION_SCHEDULER_ENABLED"] = "false"
os.environ["ADMIN_PASSWORD"] = "admin12345"
os.environ["SECRET_KEY"] = "test-secret-key-for-ui-fixtures"

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from app.database import Base, SessionLocal, assert_safe_database, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.candidate import Candidate  # noqa: E402
from app.models.coding import CandidateCodingProblem, CodingProblem  # noqa: E402
from app.models.exam import ExamSession  # noqa: E402
from app.models.mcq import CandidateMCQ, MCQQuestion  # noqa: E402
from app.models.skill_report import SkillReport  # noqa: E402
from app.models.theory import CandidateTheoryAnswer, TheoryQuestion  # noqa: E402
from app.services.admin_auth import seed_default_admin  # noqa: E402
from app.services.coding_service import seed_coding_bank  # noqa: E402
from app.services.question_selector import seed_mcq_bank  # noqa: E402
from app.services.runtime_settings import seed_runtime_settings  # noqa: E402
from app.services.skill_service import seed_skill_taxonomy  # noqa: E402
from app.services.theory_service import seed_theory_questions  # noqa: E402
from app.tracks import get_valid_track_keys  # noqa: E402

assert_safe_database()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _seed_fixtures(db) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    fixtures: dict[str, int] = {}

    def _make_cand(
        key: str,
        *,
        full_name: str,
        email: str,
        track: str,
        gen_report: dict | None,
        theory_state: str = "graded",
        coding_state: str = "full",
        missing_resume: bool = False,
        extra_skills: list[str] | None = None,
        zero_evidence_skill: bool = False,
    ) -> int:
        skills = extra_skills if extra_skills is not None else ["Python", "SQL", "FastAPI"]
        parsed = (
            None
            if missing_resume
            else {
                "skills": skills,
                "projects": [
                    {
                        "name": "Fixture Project",
                        "description": "Built service with Python and SQLite.",
                        "technologies_used": ["Python", "SQLite"],
                        "candidate_role": "Developer",
                    }
                ],
                "education": [],
            }
        )
        cand = Candidate(
            full_name=full_name,
            email=email,
            phone="9876543210",
            college="Test Institute",
            degree="B.Tech CSE",
            graduation_year=2026,
            cgpa_or_percentage="8.5 CGPA",
            track=track,
            resume_status="FALLBACK" if missing_resume else "READY",
            resume_needs_review=False,
            exam_status="COMPLETED",
            parsed_resume_json=json.dumps(parsed) if parsed else None,
            mcq_generation_report_json=json.dumps(gen_report) if gen_report is not None else None,
        )
        db.add(cand)
        db.flush()

        sess = ExamSession(
            candidate_id=cand.id,
            exam_mode="fixed_all_visible",
            aptitude_started_at=now - timedelta(minutes=25),
            aptitude_submitted_at=now - timedelta(minutes=20),
            aptitude_score=3,
            aptitude_total=5,
            aptitude_target_count=5,
            aptitude_time_limit_minutes=7,
            theory_started_at=now - timedelta(minutes=20),
            theory_submitted_at=now - timedelta(minutes=12),
            theory_score=16.5 if theory_state in ("graded", "overridden") else 0.0,
            theory_max_score=25.0,
            theory_target_count=5,
            theory_time_limit_minutes=15,
            theory_grading_status="graded" if theory_state == "graded" else ("needs_review" if theory_state == "overridden" else "pending"),
            mcq_started_at=now - timedelta(minutes=12),
            mcq_submitted_at=now - timedelta(minutes=7),
            mcq_resume_score=3 if gen_report and gen_report.get("generated", 0) > 0 else 0,
            mcq_resume_total=5,
            mcq_bank_score=7,
            mcq_bank_total=7,
            mcq_total_score=10,
            mcq_total_questions=12,
            mcq_target_count=12,
            mcq_time_limit_minutes=15,
            coding_started_at=now - timedelta(minutes=7),
            coding_submitted_at=now - timedelta(minutes=1),
            coding_target_count=2,
            coding_time_limit_minutes=27,
            coding_score_percent=100.0 if coding_state == "full" else (50.0 if coding_state == "partial" else 0.0),
        )
        db.add(sess)

        # Add 2 MCQs (1 aptitude + 1 technical_mcq)
        bank_q = db.query(MCQQuestion).filter(MCQQuestion.track == track, MCQQuestion.source_type == "bank").first()
        apt_q = db.query(MCQQuestion).filter(MCQQuestion.section_type == "aptitude").first()
        if apt_q:
            db.add(
                CandidateMCQ(
                    candidate_id=cand.id,
                    question_id=apt_q.id,
                    section_type="aptitude",
                    order_index=1,
                    shuffled_options_json=apt_q.options_json,
                    correct_index=apt_q.correct_index,
                    selected_index=apt_q.correct_index,
                    is_correct=True,
                    source_type="bank",
                )
            )
        if bank_q:
            db.add(
                CandidateMCQ(
                    candidate_id=cand.id,
                    question_id=bank_q.id,
                    section_type="technical_mcq",
                    order_index=1,
                    shuffled_options_json=bank_q.options_json,
                    correct_index=bank_q.correct_index,
                    selected_index=bank_q.correct_index,
                    is_correct=True,
                    source_type="resume_fallback" if (gen_report and gen_report.get("generated", 0) == 0) else "bank",
                )
            )

        # Add 1 Theory answer
        tq = db.query(TheoryQuestion).filter(TheoryQuestion.track == track).first()
        if tq:
            db.add(
                CandidateTheoryAnswer(
                    candidate_id=cand.id,
                    question_id=tq.id,
                    order_index=1,
                    answer_text="Sample theory answer explaining core concepts clearly.",
                    char_count=56,
                    word_count=8,
                    max_score=5.0,
                    final_score=4.0 if theory_state in ("graded", "overridden") else 0.0,
                    override_score=4.5 if theory_state == "overridden" else None,
                    override_by="admin" if theory_state == "overridden" else None,
                    override_reason="Verified bonus point" if theory_state == "overridden" else None,
                    status="graded" if theory_state in ("graded", "overridden") else "pending",
                )
            )

        # Add 1 Coding assignment
        cp = db.query(CodingProblem).filter(CodingProblem.track == track).first()
        if cp:
            db.add(
                CandidateCodingProblem(
                    candidate_id=cand.id,
                    problem_id=cp.id,
                    order_index=1,
                    submitted_code=cp.starter_code if coding_state == "starter_unchanged" else f"{cp.starter_code}\n# solved",
                    hidden_passed=0 if coding_state == "starter_unchanged" else (1 if coding_state == "partial" else 3),
                    hidden_total=3,
                    score_percent=0.0 if coding_state == "starter_unchanged" else (33.3 if coding_state == "partial" else 100.0),
                )
            )

        # SkillReport
        skill_rows = [
            {"skill_name": "Python", "percentage": 100.0, "classification": "strong", "evidence_count": 8, "mcq_evidence": 5, "coding_evidence": 3, "adaptive_weak_flag": False},
        ]
        if zero_evidence_skill:
            skill_rows.append({"skill_name": "SQL", "percentage": None, "classification": "insufficient_evidence", "evidence_count": 0, "mcq_evidence": 0, "coding_evidence": 0, "adaptive_weak_flag": False})
        db.add(
            SkillReport(
                candidate_id=cand.id,
                track=track,
                skill_scores_json=json.dumps(skill_rows),
                resume_signals_json=json.dumps({"claimed_not_demonstrated": ["SQL"] if zero_evidence_skill else [], "demonstrated_not_claimed": []}),
                narrative_json=json.dumps({"summary": "Fixture skill summary.", "strengths": ["Python"], "weaknesses": [], "recommended_focus_areas": [], "suggested_interview_questions": [], "resume_versus_evidence_notes": []}),
                report_version="1.0",
                model_name="qwen2.5:3b",
            )
        )

        db.commit()
        fixtures[key] = cand.id
        return cand.id

    for tr in get_valid_track_keys():
        _make_cand(
            f"track_{tr}_success",
            full_name=f"Fixture {tr}",
            email=f"fix_{tr}@example.com",
            track=tr,
            gen_report={"status": "OK", "requested": 6, "generated": 4, "fallback": 1, "rejected": {"duplicate": 2}, "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 38200.0},
        )

    _make_cand(
        "partial_fallback_zero_ev",
        full_name="Partial Fallback Zero Ev",
        email="fix_pf@example.com",
        track="python",
        gen_report={"status": "PARTIAL_FALLBACK", "requested": 6, "generated": 0, "fallback": 5, "rejected": {"guard": 7, "verification": 1}, "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 51200.0},
        theory_state="overridden",
        coding_state="partial",
        zero_evidence_skill=True,
    )
    _make_cand(
        "no_gen_missing_resume",
        full_name="No Gen Missing Resume",
        email="fix_nogen@example.com",
        track="python",
        gen_report=None,
        theory_state="pending",
        coding_state="starter_unchanged",
        missing_resume=True,
    )
    _make_cand(
        "running_gen",
        full_name="Running Gen",
        email="fix_run@example.com",
        track="python",
        gen_report={"status": "RUNNING", "requested": 6, "generated": 2, "fallback": 0, "started_at": now.isoformat()},
    )
    _make_cand(
        "failed_gen",
        full_name="Failed Gen",
        email="fix_fail@example.com",
        track="python",
        gen_report={"status": "FAILED", "requested": 6, "generated": 0, "fallback": 5, "reason": "Ollama timeout", "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 150000.0},
    )
    _make_cand(
        "long_name_60_skills",
        full_name="Alexandria Maximiliana Bartholomew-Fitzwilliam III",
        email="fix_long@example.com",
        track="python",
        gen_report={"status": "OK", "requested": 6, "generated": 5, "fallback": 0, "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 42000.0},
        extra_skills=[f"Skill_{i:02d}_LongSkillTag" for i in range(60)],
    )
    _make_cand(
        "special_chars_xss",
        full_name="O'Connor <script>alert(1)</script> & Co.",
        email="fix_xss@example.com",
        track="python",
        gen_report={"status": "OK", "requested": 6, "generated": 3, "fallback": 2, "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 35000.0},
        extra_skills=["<img src=x onerror=alert(1)>", "C++ & Python", "SQL's \"Joins\""],
    )
    return fixtures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="reports/ui_before")
    args = parser.parse_args()

    out_dir = BASE_DIR / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    init_db()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_default_admin(db)
        seed_runtime_settings(db)
        seed_skill_taxonomy(db)
        seed_mcq_bank(db)
        seed_coding_bank(db)
        seed_theory_questions(db)
        fixtures = _seed_fixtures(db)
    finally:
        db.close()

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    time.sleep(1.5)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width, height in [(1440, 900), (1024, 768)]:
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                page.goto(f"http://127.0.0.1:{port}/admin/login", wait_until="networkidle")
                page.fill('input[name="username"]', "admin")
                page.fill('input[name="password"]', "admin12345")
                page.click('button[type="submit"]')
                page.wait_for_url(f"http://127.0.0.1:{port}/admin**")

                for name, cid in fixtures.items():
                    page.goto(f"http://127.0.0.1:{port}/admin/candidates/{cid}", wait_until="networkidle")
                    if name == "special_chars_xss":
                        html = page.content()
                        assert "<script>alert(1)</script>" not in html, "Unescaped script tag in HTML!"
                        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
                    shot_path = out_dir / f"{name}_{width}.png"
                    page.screenshot(path=str(shot_path), full_page=True)
                    print(f"SAVED {shot_path.relative_to(BASE_DIR)}")
                ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        t.join(timeout=3)


if __name__ == "__main__":
    main()
