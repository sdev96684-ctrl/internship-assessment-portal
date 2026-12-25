"""Regression and Playwright tests for Phase 5: 2.2 (copy, screenshot, and devtools protection)."""

import json
import socket
import threading
import time
import uuid
from datetime import datetime, timezone

import uvicorn
from playwright.sync_api import sync_playwright

from app.database import SessionLocal
from app.main import app
from app.models.candidate import Candidate
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.integrity import compute_integrity_indicator
from tests.conftest import get_csrf_headers


def _create_mcq_candidate(db) -> Candidate:
    cand = Candidate(
        full_name="Copy Protect Tester",
        email=f"cp_{uuid.uuid4().hex[:8]}@example.com",
        phone="9876543210",
        college="Test College",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        track="python",
        resume_status="READY",
        exam_status="MCQ_IN_PROGRESS",
        consent_given=True,
        session_token=uuid.uuid4().hex,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)

    sess = ExamSession(
        candidate_id=cand.id,
        exam_mode="fixed",
        mcq_started_at=datetime.now(timezone.utc),
        mcq_deadline_at=datetime.fromtimestamp(time.time() + 900, tz=timezone.utc),
    )
    db.add(sess)
    mcqs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.is_active.is_(True)).limit(2).all()
    for idx, q in enumerate(mcqs, start=1):
        db.add(
            CandidateMCQ(
                candidate_id=cand.id,
                question_id=q.id,
                order_index=idx,
                shuffled_options_json=q.options_json,
                correct_index=q.correct_index,
                source_type="bank",
            )
        )
    db.commit()
    return cand


def test_new_copy_and_screenshot_event_types_logged_and_scored(client):
    """All 2.2 event types log key_combo, popup_shown, attempt_total and feed into compute_integrity_indicator."""
    db = SessionLocal()
    try:
        cand = _create_mcq_candidate(db)
        client.cookies.set("candidate_session", cand.session_token)
        csrf = get_csrf_headers(client)

        event_types = [
            ("copy_attempt", "copy"),
            ("cut_attempt", "cut"),
            ("paste_blocked", "Paste"),
            ("screenshot_attempt", "PrintScreen"),
            ("print_attempt", "Ctrl+P"),
            ("contextmenu_attempt", "contextmenu"),
            ("devtools_shortcut", "F12"),
        ]
        for idx, (ev_type, key) in enumerate(event_types, start=1):
            resp = client.post(
                "/api/exam/proctor-event",
                json={
                    "round_name": "mcq",
                    "event_type": ev_type,
                    "section": "question_1",
                    "key_combo": key,
                    "popup_shown": idx == 1,
                    "attempt_total": idx,
                },
                headers=csrf,
            )
            assert resp.status_code == 200
            assert resp.json()["status"] == "logged"

        ind = compute_integrity_indicator(db, cand.id)
        assert ind["total_events"] == 7
        for ev_type, _ in event_types:
            assert ind["counts"][ev_type] == 1
        assert ind["level"] == "High Review Needed"

        # Candidate cannot read admin integrity view
        admin_resp = client.get(f"/admin/candidates/{cand.id}", follow_redirects=False)
        assert admin_resp.status_code in (303, 401, 403)
    finally:
        db.close()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_live_server(port: int):
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.1)
    return server, thread


def test_playwright_copy_warning_modal_and_repeated_attempts():
    """Playwright verifies copy/contextmenu/PrintScreen show warning modal without creating focus_lost events."""
    db = SessionLocal()
    try:
        cand = _create_mcq_candidate(db)
        cand_id = cand.id
        token = cand.session_token
    finally:
        db.close()

    port = _free_port()
    server, thread = _start_live_server(port)
    base_url = f"http://127.0.0.1:{port}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            context.add_cookies([{"name": "candidate_session", "value": token, "url": base_url}])
            page = context.new_page()
            page.goto(f"{base_url}/exam/mcq", wait_until="networkidle")
            if page.locator("#start-stage-btn").is_visible():
                page.click("#start-stage-btn")
            page.wait_for_selector("#all-questions-list input[type='radio'], #options-list input[type='radio']")

            # Trigger copy on question area
            page.dispatch_event("#question-area", "copy")
            page.wait_for_selector("#integrity-warning-modal:not(.hidden)")
            modal_text = page.text_content("#integrity-warning-text") or ""
            assert "Notice: Copying and screenshots are not permitted during this assessment." in modal_text
            page.click("#integrity-warning-ack-btn")

            # Trigger 4 more violations (PrintScreen, F12, Ctrl+P, contextmenu) -> 5 total
            page.keyboard.press("PrintScreen")
            page.keyboard.press("F12")
            page.keyboard.press("Control+p")
            page.dispatch_event("#question-area", "contextmenu")
            page.wait_for_timeout(400)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3)

    db = SessionLocal()
    try:
        events = (
            db.query(TabSwitchEvent)
            .filter(TabSwitchEvent.candidate_id == cand_id, TabSwitchEvent.is_suppressed.is_(False))
            .all()
        )
        types = [e.event_type for e in events]
        assert "copy_attempt" in types
        assert "screenshot_attempt" in types
        assert "devtools_shortcut" in types
        assert "print_attempt" in types
        assert "contextmenu_attempt" in types
        # Warning modal itself must NOT create any focus_lost event
        assert "focus_lost" not in types
    finally:
        db.close()
