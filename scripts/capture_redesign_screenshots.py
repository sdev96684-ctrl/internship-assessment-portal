"""Capture Admin UI redesign screenshots at specified widths in Playwright Chromium.

Uses an isolated temporary SQLite database per process so portal.db is untouched.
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

TMP_DB = Path(tempfile.gettempdir()) / f"ui_redesign_{os.getpid()}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DB.as_posix()}"
os.environ["RETENTION_SCHEDULER_ENABLED"] = "false"
os.environ["ADMIN_PASSWORD"] = "admin12345"
os.environ["SECRET_KEY"] = "test-secret-key-for-ui-redesign"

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
from app.services.aptitude_service import seed_aptitude_questions  # noqa: E402
from app.services.coding_service import seed_coding_bank  # noqa: E402
from app.services.question_selector import seed_mcq_bank  # noqa: E402
from app.services.runtime_settings import seed_runtime_settings  # noqa: E402
from app.services.skill_service import seed_skill_taxonomy  # noqa: E402
from app.services.theory_service import seed_theory_questions  # noqa: E402

assert_safe_database()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _seed_sample_data(db) -> int:
    now = datetime.now(timezone.utc)
    sample_specs = [
        ("Dev Soni", "dev@example.com", "python", "SHORTLISTED", 4, 18.0, 11, 100.0),
        ("Ananya Patel", "ananya@example.com", "ai_data_science", "PENDING", 5, 21.5, 10, 85.0),
        ("Rohan Mehta", "rohan@example.com", "data_analyst", "PENDING", 3, 15.5, 9, 70.0),
        ("Priya Sharma", "priya@example.com", "python", "REJECTED", 2, 12.0, 6, 40.0),
    ]
    first_id = 1
    for idx, (name, email, track, admin_st, apt_sc, th_sc, mcq_sc, cod_pct) in enumerate(sample_specs):
        cand = Candidate(
            full_name=name,
            email=email,
            phone=f"987654321{idx}",
            college="JG University",
            degree="B.Tech CSE",
            graduation_year=2027,
            cgpa_or_percentage="8.4 CGPA",
            track=track,
            resume_status="READY",
            resume_needs_review=False,
            exam_status="COMPLETED",
            admin_status=admin_st,
            created_at=now - timedelta(days=idx * 2),
            parsed_resume_json=json.dumps(
                {
                    "skills": ["Python", "SQL", "FastAPI", "Git"],
                    "projects": [{"name": "API Service", "description": "FastAPI backend", "technologies_used": ["Python", "FastAPI"], "candidate_role": "Developer"}],
                    "education": [],
                }
            ),
            mcq_generation_report_json=json.dumps(
                {
                    "status": "OK" if idx != 0 else "PARTIAL_FALLBACK",
                    "requested": 6,
                    "generated": 4 if idx != 0 else 0,
                    "fallback": 1 if idx != 0 else 5,
                    "rejected": {"guard": 2} if idx == 0 else {"duplicate": 1},
                    "started_at": (now - timedelta(hours=1)).isoformat(),
                    "finished_at": (now - timedelta(minutes=59)).isoformat(),
                    "duration_ms": 42000.0,
                }
            ),
        )
        db.add(cand)
        db.flush()
        if idx == 0:
            first_id = cand.id
        sess = ExamSession(
            candidate_id=cand.id,
            exam_mode="fixed_all_visible",
            aptitude_started_at=now - timedelta(minutes=30),
            aptitude_submitted_at=now - timedelta(minutes=26),
            aptitude_score=apt_sc,
            aptitude_total=5,
            theory_started_at=now - timedelta(minutes=26),
            theory_submitted_at=now - timedelta(minutes=16),
            theory_score=th_sc,
            theory_max_score=25.0,
            theory_grading_status="needs_review" if idx == 0 else "graded",
            mcq_started_at=now - timedelta(minutes=16),
            mcq_submitted_at=now - timedelta(minutes=10),
            mcq_resume_score=4,
            mcq_resume_total=5,
            mcq_bank_score=mcq_sc - 4,
            mcq_bank_total=7,
            mcq_total_score=mcq_sc,
            mcq_total_questions=12,
            coding_started_at=now - timedelta(minutes=10),
            coding_submitted_at=now - timedelta(minutes=2),
            coding_score_percent=cod_pct,
        )
        db.add(sess)
        if idx == 0:
            apt_q = db.query(MCQQuestion).filter(MCQQuestion.section_type == "aptitude").first()
            if apt_q:
                db.add(CandidateMCQ(candidate_id=cand.id, question_id=apt_q.id, section_type="aptitude", order_index=1, shuffled_options_json=apt_q.options_json, correct_index=apt_q.correct_index, selected_index=apt_q.correct_index, is_correct=True, source_type="bank"))
            for i, q in enumerate(db.query(MCQQuestion).filter(MCQQuestion.track == track, MCQQuestion.source_type == "bank").limit(12).all(), 1):
                db.add(CandidateMCQ(candidate_id=cand.id, question_id=q.id, section_type="technical_mcq", order_index=i, shuffled_options_json=q.options_json, correct_index=q.correct_index, selected_index=q.correct_index, is_correct=True, source_type="resume_fallback" if i <= 5 else "bank"))
            tq = db.query(TheoryQuestion).filter(TheoryQuestion.track == track).first()
            if tq:
                db.add(CandidateTheoryAnswer(candidate_id=cand.id, question_id=tq.id, order_index=1, answer_text="Python functions and OOP answer.", char_count=34, word_count=5, max_score=5.0, final_score=4.0, status="needs_review"))
            cp = db.query(CodingProblem).filter(CodingProblem.track == track).first()
            if cp:
                db.add(CandidateCodingProblem(candidate_id=cand.id, problem_id=cp.id, order_index=1, submitted_code=f"{cp.starter_code}\n# solved", hidden_passed=3, hidden_total=3, score_percent=100.0))
            db.add(SkillReport(candidate_id=cand.id, track=track, skill_scores_json=json.dumps([{"skill_name": "Python", "percentage": 96.0, "classification": "strong", "evidence_count": 12, "assessed_in_track": True}]), resume_signals_json=json.dumps({"claimed_not_demonstrated": [], "demonstrated_not_claimed": [], "listed_not_assessed": ["SQL"]}), narrative_json=json.dumps({"summary": "Strong Python.", "strengths": ["Python"], "weaknesses": [], "recommended_focus_areas": [], "suggested_interview_questions": [], "resume_versus_evidence_notes": []}), report_version="2.0", model_name="deterministic-template"))
    db.commit()
    return first_id


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--pages", default="login,dashboard,styleguide,detail")
    parser.add_argument("--widths", default="1440,390")
    args = parser.parse_args()

    out_dir = BASE_DIR / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    widths = [int(w.strip()) for w in args.widths.split(",") if w.strip()]
    pages = [p.strip() for p in args.pages.split(",") if p.strip()]

    init_db()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_default_admin(db)
        seed_runtime_settings(db)
        seed_skill_taxonomy(db)
        seed_mcq_bank(db)
        seed_aptitude_questions(db)
        seed_coding_bank(db)
        seed_theory_questions(db)
        cid = _seed_sample_data(db)
    finally:
        db.close()

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    time.sleep(1.5)

    route_map = {
        "login": "/admin/login",
        "dashboard": "/admin",
        "candidates": "/admin/candidates",
        "styleguide": "/admin/_styleguide",
        "detail": f"/admin/candidates/{cid}",
    }

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width in widths:
                height = 900 if width >= 1024 else 844
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                if "login" in pages:
                    page.goto(f"http://127.0.0.1:{port}/admin/login", wait_until="networkidle")
                    page.screenshot(path=str(out_dir / f"login_{width}.png"), full_page=True)
                    print(f"SAVED {args.out_dir}/login_{width}.png")

                page.goto(f"http://127.0.0.1:{port}/admin/login", wait_until="networkidle")
                page.fill('input[name="username"]', "admin")
                page.fill('input[name="password"]', "admin12345")
                page.click('button[type="submit"]')
                page.wait_for_url(f"http://127.0.0.1:{port}/admin**")

                for pkey in pages:
                    if pkey == "login":
                        continue
                    url = f"http://127.0.0.1:{port}{route_map[pkey]}"
                    page.goto(url, wait_until="networkidle")
                    page.screenshot(path=str(out_dir / f"{pkey}_{width}.png"), full_page=True)
                    print(f"SAVED {args.out_dir}/{pkey}_{width}.png")
                ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        t.join(timeout=3)


if __name__ == "__main__":
    main()
