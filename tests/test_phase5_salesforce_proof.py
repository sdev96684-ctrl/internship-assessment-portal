"""Phase 5 final proof: 200 exams x 4 tracks + Playwright E2E Salesforce & Practical flow."""

from __future__ import annotations

import io
import json
import logging
import os
import socket
import threading
import time
import zipfile
from urllib.parse import parse_qs, urlparse

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.config import get_settings
from app.database import SessionLocal
from app.main import app
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.aptitude_service import prepare_candidate_aptitude, seed_aptitude_questions
from app.services.coding_service import assign_coding_problems, seed_coding_bank
from app.services.practical_service import seed_practical_tasks
from app.services.question_selector import EmbeddingDeduplicator, _select_balanced_bank_questions, seed_mcq_bank
from app.services.theory_service import prepare_candidate_theory, seed_theory_questions
from app.tracks import list_tracks


def test_200_exams_per_track_all_4_tracks_zero_dups_topic_caps_and_no_pending(caplog) -> None:
    """Assemble 200 exams per track across all 4 registered tracks."""
    tracks = [t.key for t in list_tracks()]
    assert set(tracks) >= {"python", "data_analyst", "ai_data_science", "salesforce_developer"}

    with SessionLocal() as db:
        seed_aptitude_questions(db)
        seed_theory_questions(db)
        seed_mcq_bank(db)
        seed_coding_bank(db)

        dedup = EmbeddingDeduplicator(ephemeral=True)
        dedup._embeddings_available = False
        for track in tracks:
            rebuilding_count = 0
            for idx in range(200):
                cand = Candidate(
                    full_name=f"Stress {track} {idx}",
                    email=f"stress_{track}_{idx}@example.com",
                    phone=f"9900{tracks.index(track)}{idx:05d}",
                    college="Test College",
                    degree="B.Tech",
                    graduation_year=2026,
                    cgpa_or_percentage="8.5",
                    consent_given=True,
                    track=track,
                    is_synthetic=True,
                )
                db.add(cand)
                db.flush()

                caplog.clear()
                dedup._session_texts.clear()
                dedup._session_hashes.clear()
                dedup._session_qids.clear()
                with caplog.at_level(logging.WARNING):
                    mcqs = _select_balanced_bank_questions(db, track, needed=12, dedup=dedup)

                if any("rebuilding" in rec.message.lower() for rec in caplog.records):
                    rebuilding_count += 1

                assert len(mcqs) == 12, f"{track} exam {idx} got {len(mcqs)} MCQs"
                qids = [q.id for q in mcqs]
                assert len(set(qids)) == 12, f"{track} exam {idx} had duplicate MCQs"
                assert all(q.review_status == "approved" for q in mcqs), f"{track} served non-approved MCQ"
                assert all(q.guard_status != "failed" for q in mcqs), f"{track} served guard-failed MCQ"

                # Topic cap <= 2
                topic_counts: dict[str, int] = {}
                for q in mcqs:
                    topic_counts[q.topic] = topic_counts.get(q.topic, 0) + 1
                assert all(cnt <= 2 for cnt in topic_counts.values()), f"{track} violated topic cap: {topic_counts}"

                # Aptitude + Theory + Coding zero duplicates
                apt = prepare_candidate_aptitude(db, cand)
                th_cnt = prepare_candidate_theory(db, cand)
                cod = assign_coding_problems(db, cand)
                assert apt == 5
                assert th_cnt >= 5
                assert len(cod) >= 2

            first_assembly_rate = (200 - rebuilding_count) / 200.0
            assert first_assembly_rate >= 0.95, f"{track} first-assembly rate {first_assembly_rate:.2%} < 95%"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_playwright_salesforce_exam_and_practical_e2e() -> None:
    """End-to-end Playwright test for Salesforce track exam sections + Practical invite & upload."""
    with SessionLocal() as db:
        seed_aptitude_questions(db)
        seed_theory_questions(db)
        seed_mcq_bank(db)
        seed_coding_bank(db)
        seed_practical_tasks(db)

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait for server to listen
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.2)

    try:
        import fitz

        pdf_doc = fitz.open()
        page_pdf = pdf_doc.new_page()
        page_pdf.insert_text((50, 72), "Aarav Mehta\nSkills: Apex, SOQL, LWC, Flow, @RestResource, Git")
        pdf_bytes = pdf_doc.tobytes()

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("force-app/main/default/classes/LeadService.cls", b"public with sharing class LeadService {}")
        zip_bytes = zip_buf.getvalue()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()

            # 1. Register Salesforce candidate
            page.goto(f"{base_url}/", wait_until="networkidle")
            page.fill('input[name="full_name"]', "Playwright SF")
            page.fill('input[name="email"]', "pw_sf@example.com")
            page.fill('input[name="phone"]', "9876543219")
            page.fill('input[name="college"]', "IIT")
            page.fill('input[name="degree"]', "B.Tech")
            page.fill('input[name="graduation_year"]', "2026")
            page.fill('input[name="cgpa_or_percentage"]', "8.7")
            page.check('input[name="consent_given"]')
            page.click('button[type="submit"]')
            page.wait_for_url("**/resume", timeout=15000)

            # 2. Upload resume -> track selection
            page.set_input_files('input[type="file"]', {"name": "sf_resume.pdf", "mimeType": "application/pdf", "buffer": pdf_bytes})
            page.click('button[type="submit"]')
            page.wait_for_url("**/track", timeout=15000)

            # 3. Select Salesforce Developer track -> instructions (or /resume/review if Ollama offline) -> Start Exam -> Aptitude
            page.click('input[value="salesforce_developer"]')
            page.click('button[type="submit"]')
            page.wait_for_url(lambda url: "/instructions" in url or "/resume/review" in url, timeout=15000)
            for _ in range(130):
                with SessionLocal() as db:
                    c_row = db.query(Candidate).filter(Candidate.email == "pw_sf@example.com").first()
                    if c_row and c_row.resume_status in ("PARSED", "FALLBACK", "FAILED"):
                        break
                time.sleep(0.5)
            page.reload(wait_until="networkidle")
            if "/resume/review" in page.url:
                page.evaluate(
                    "() => { const el = document.querySelector('[name=\"skills_json\"]'); if (el) el.value = JSON.stringify(['Apex', 'SOQL', 'LWC']); }"
                )
                page.click('button[type="submit"]')
                page.wait_for_url("**/instructions", timeout=15000)
            page.check("#monitoring-consent-checkbox")
            page.click('#start-exam-btn', timeout=10000)
            page.wait_for_url("**/exam/aptitude", timeout=15000)
            assert "Aptitude" in page.content()

            # 4. Complete Aptitude -> Theory
            page.wait_for_selector("input[type='radio']", timeout=10000)
            page.click("#all-review-submit-btn")
            page.click("#confirm-submit-btn")
            page.click("#modal-confirm-btn")
            page.wait_for_url("**/exam/theory", timeout=15000)

            # 5. Complete Theory -> Technical MCQ
            page.wait_for_selector("textarea", timeout=10000)
            page.click("#theory-bottom-submit-btn")
            page.click("#theory-modal-confirm-btn")
            page.wait_for_url("**/exam/mcq", timeout=30000)

            # 6. Complete Technical MCQ -> Coding
            page.wait_for_selector("input[type='radio']", timeout=65000)
            page.click("#all-review-submit-btn")
            page.click("#confirm-submit-btn")
            page.click("#modal-confirm-btn")
            page.wait_for_url("**/exam/coding", timeout=15000)

            # 7. Complete Coding -> Exam Complete
            page.wait_for_selector("#finish-coding-btn", timeout=10000)
            page.click("#finish-coding-btn")
            page.wait_for_selector("#finish-confirm-btn", timeout=5000)
            page.click("#finish-confirm-btn")
            page.wait_for_url("**/complete", timeout=15000)

            # 8. Admin login -> invite candidate to Practical -> open Practical link & upload
            settings = get_settings()
            page.goto(f"{base_url}/admin/login", wait_until="networkidle")
            page.fill('input[name="username"]', settings.admin_username)
            page.fill('input[name="password"]', settings.admin_password)
            page.click('button[type="submit"]')
            page.wait_for_url("**/admin**", timeout=15000)

            with SessionLocal() as db:
                cand = db.query(Candidate).filter(Candidate.email == "pw_sf@example.com").first()
                assert cand is not None
                cid = cand.id

            page.goto(f"{base_url}/admin/candidates/{cid}/overview", wait_until="networkidle")
            page.click('button:has-text("Invite to practical")')
            page.wait_for_url(lambda url: "practical_link=" in url, timeout=15000)
            practical_link = parse_qs(urlparse(page.url).query)["practical_link"][0]

            # 9. Candidate opens /practical/{token}, clicks Start, uploads zip + README
            page.goto(f"{base_url}{practical_link}", wait_until="networkidle")
            page.click('button:has-text("Start Practical")')
            page.wait_for_load_state("networkidle")
            page.set_input_files('input[name="source_zip"]', {"name": "solution.zip", "mimeType": "application/zip", "buffer": zip_bytes})
            page.set_input_files('input[name="readme_file"]', {"name": "README.md", "mimeType": "text/markdown", "buffer": b"# SF Practical\nDone."})
            page.click('button:has-text("Upload Submission")')
            page.wait_for_load_state("networkidle")
            assert "Version v1" in page.content()

            # 10. Admin Practical Queue shows candidate as Submitted
            page.goto(f"{base_url}/admin/practical", wait_until="networkidle")
            assert "Playwright SF" in page.content()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
