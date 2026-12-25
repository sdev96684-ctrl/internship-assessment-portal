"""Phase 4 tests: Admin Candidate Detail relapse protection & Playwright layout checks."""

from __future__ import annotations

import json
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import uvicorn
from playwright.sync_api import sync_playwright

from app.database import SessionLocal
from app.labels import (
    ADMIN_STATUS_LABELS,
    EXAM_MODE_LABELS,
    EXAM_STATUS_LABELS,
    GENERATION_STATUS_LABELS,
    RESUME_STATUS_LABELS,
    SOURCE_TYPE_LABELS,
    THEORY_GRADING_STATUS_LABELS,
)
from app.main import app
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.admin_view import build_candidate_detail_view
from app.tracks import get_valid_track_keys


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_every_registered_enum_has_non_empty_label():
    for mapping in (
        ADMIN_STATUS_LABELS,
        EXAM_STATUS_LABELS,
        EXAM_MODE_LABELS,
        RESUME_STATUS_LABELS,
        SOURCE_TYPE_LABELS,
        GENERATION_STATUS_LABELS,
        THEORY_GRADING_STATUS_LABELS,
    ):
        assert mapping
        for k, v in mapping.items():
            assert k and v and v.strip()


def test_reconciliation_and_source_counts_for_all_tracks_and_states():
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        for tr in get_valid_track_keys():
            for st_key, gen_rep in (
                ("ok", {"status": "OK", "requested": 6, "generated": 5, "fallback": 0, "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 25000}),
                ("fb", {"status": "PARTIAL_FALLBACK", "requested": 6, "generated": 0, "fallback": 5, "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 45000}),
                ("fail", {"status": "FAILED", "requested": 6, "generated": 0, "fallback": 5, "reason": "Timeout", "started_at": now.isoformat(), "finished_at": now.isoformat(), "duration_ms": 150000}),
                ("none", None),
            ):
                uid = uuid.uuid4().hex[:8]
                cand = Candidate(
                    full_name=f"Relapse {tr} {st_key}",
                    email=f"rel_{tr}_{st_key}_{uid}@example.com",
                    phone="9876543210",
                    college="Test College",
                    degree="B.Tech",
                    graduation_year=2026,
                    cgpa_or_percentage="8.5",
                    track=tr,
                    resume_status="READY",
                    exam_status="COMPLETED",
                    admin_status="PENDING",
                    mcq_generation_report_json=json.dumps(gen_rep) if gen_rep is not None else None,
                )
                db.add(cand)
                db.flush()

                sess = ExamSession(
                    candidate_id=cand.id,
                    exam_mode="fixed_all_visible",
                    aptitude_score=4,
                    aptitude_total=5,
                    theory_score=18.0,
                    theory_max_score=25.0,
                    theory_grading_status="graded",
                    mcq_total_score=10,
                    mcq_total_questions=12,
                    coding_score_percent=85.0,
                )
                db.add(sess)
                db.flush()

                qs = db.query(MCQQuestion).filter(MCQQuestion.track == tr, MCQQuestion.source_type == "bank").limit(12).all()
                mcq_rows = []
                for idx, q in enumerate(qs, start=1):
                    src = "resume" if (st_key == "ok" and idx <= 5) else ("resume_fallback" if idx <= 5 else "bank")
                    a = CandidateMCQ(
                        candidate_id=cand.id,
                        question_id=q.id,
                        section_type="technical_mcq",
                        order_index=idx,
                        shuffled_options_json=q.options_json,
                        correct_index=q.correct_index,
                        selected_index=q.correct_index if idx <= 10 else ((q.correct_index + 1) % 4),
                        is_correct=(idx <= 10),
                        source_type=src,
                    )
                    mcq_rows.append((a, q))

                vm = build_candidate_detail_view(
                    db,
                    cand,
                    sess,
                    mcq_rows=mcq_rows,
                    mcq_gen_report=gen_rep,
                    resume_confidence_raw=None,
                    job_models={},
                    ollama_reachable=True,
                )
                assert vm.scores.reconciliation_ok is True
                assert vm.scores.resume_ai_count + vm.scores.resume_fallback_count + vm.scores.standard_bank_count == len(mcq_rows)
                assert abs(sum(r.contribution for r in vm.scores.weighted_breakdown) - vm.scores.weighted_total) <= 0.1
    finally:
        db.close()


def test_playwright_admin_detail_no_overflow_escaping_chip_toggle_and_anchor(client):
    """Verify 1440 & 1024 viewports: no horizontal scroll, no console errors, XSS escaped, chip toggle & anchor."""
    db = SessionLocal()
    try:
        uid = uuid.uuid4().hex[:8]
        now = datetime.now(timezone.utc)
        cand = Candidate(
            full_name="O'Connor <script>alert(1)</script> LongNameCandidate",
            email=f"pw_admin_{uid}@example.com",
            phone="9876543210",
            college="VeryLongCollegeNameWithoutSpaces_ABCDEFGHIJKLMNOPQRSTUV",
            degree="B.Tech CSE",
            graduation_year=2026,
            cgpa_or_percentage="8.8",
            track="python",
            resume_status="READY",
            exam_status="COMPLETED",
            admin_status="PENDING",
            parsed_resume_json=json.dumps(
                {
                    "skills": ["<img src=x onerror=alert(1)>"] + [f"Skill_{i:02d}" for i in range(30)],
                    "projects": [],
                    "education": [],
                }
            ),
            mcq_generation_report_json=json.dumps(
                {
                    "status": "PARTIAL_FALLBACK",
                    "requested": 6,
                    "generated": 0,
                    "fallback": 5,
                    "rejected": {"guard": 3},
                    "started_at": now.isoformat(),
                    "finished_at": now.isoformat(),
                    "duration_ms": 40000,
                }
            ),
        )
        db.add(cand)
        db.flush()
        sess = ExamSession(
            candidate_id=cand.id,
            exam_mode="fixed_all_visible",
            aptitude_started_at=now - timedelta(minutes=10),
            aptitude_submitted_at=now - timedelta(minutes=7),
            aptitude_score=3,
            aptitude_total=5,
            mcq_total_score=10,
            mcq_total_questions=12,
            coding_score_percent=100.0,
        )
        db.add(sess)
        db.flush()
        qs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.source_type == "bank").limit(12).all()
        for idx, q in enumerate(qs, start=1):
            db.add(
                CandidateMCQ(
                    candidate_id=cand.id,
                    question_id=q.id,
                    section_type="technical_mcq",
                    order_index=idx,
                    shuffled_options_json=q.options_json,
                    correct_index=q.correct_index,
                    selected_index=q.correct_index,
                    is_correct=True,
                    source_type="resume_fallback" if idx <= 5 else "bank",
                )
            )
        db.commit()
        cid = cand.id
    finally:
        db.close()

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(60):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                break
        except OSError:
            time.sleep(0.25)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width, height in [(1440, 900), (1024, 768)]:
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                console_errors: list[str] = []
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

                page.goto(f"http://127.0.0.1:{port}/admin/login", wait_until="networkidle")
                page.fill('input[name="username"]', "admin")
                page.fill('input[name="password"]', "admin12345")
                page.click('button[type="submit"]')
                page.wait_for_url(f"http://127.0.0.1:{port}/admin**")

                page.goto(f"http://127.0.0.1:{port}/admin/candidates/{cid}", wait_until="networkidle")
                html = page.content()
                assert "<script>alert(1)</script>" not in html
                assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html

                # No horizontal scroll on overview
                overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                assert not overflow, f"Horizontal overflow detected at width {width}"

                # Diagnostics link from overview navigates to resume#generation-diagnostics and opens it
                diag_link = page.locator(f'a[href="/admin/candidates/{cid}/resume#generation-diagnostics"]').first
                assert diag_link.is_visible()
                diag_link.click()
                page.wait_for_url(f"http://127.0.0.1:{port}/admin/candidates/{cid}/resume#generation-diagnostics")
                assert page.locator("#generation-diagnostics").is_visible()

                # No horizontal scroll on resume tab + 20-chip toggle
                overflow_res = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                assert not overflow_res, f"Horizontal overflow detected on resume tab at width {width}"

                visible_before = page.locator("#resume-skills-list .tag-chip:visible").count()
                assert visible_before == 20
                page.click("#toggle-all-skills-btn")
                visible_after = page.locator("#resume-skills-list .tag-chip:visible").count()
                assert visible_after == 31

                assert not console_errors, f"Console errors at width {width}: {console_errors}"
                ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        t.join(timeout=3)
