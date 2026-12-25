"""Regression and Playwright tests for Phase 4: 1.2 (false integrity signals)."""

import json
import socket
import threading
import time
import uuid

import uvicorn
from playwright.sync_api import sync_playwright

from app.database import SessionLocal
from app.main import app
from app.models.candidate import Candidate
from app.models.exam import ExamSession, TabSwitchEvent
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.coding_service import assign_coding_problems
from app.services.integrity import compute_integrity_indicator
from tests.conftest import get_csrf_headers


def _create_candidate(db, exam_status: str = "MCQ_IN_PROGRESS", track: str = "python") -> Candidate:
    cand = Candidate(
        full_name="Integrity Tester",
        email=f"integ_{uuid.uuid4().hex[:8]}@example.com",
        phone="9876543210",
        college="Test College",
        degree="B.Tech",
        graduation_year=2026,
        cgpa_or_percentage="8.5",
        track=track,
        resume_status="READY",
        exam_status=exam_status,
        consent_given=True,
        session_token=uuid.uuid4().hex,
    )
    db.add(cand)
    db.commit()
    db.refresh(cand)
    return cand


def test_proctor_raw_metadata_and_clock_gating(client):
    """Proctor endpoint stores raw metadata & duration_ms, and suppresses events when clock is not running."""
    db = SessionLocal()
    try:
        cand = _create_candidate(db, exam_status="READY")
        client.cookies.set("candidate_session", cand.session_token)
        csrf = get_csrf_headers(client)

        # Clock not running yet -> must be suppressed
        r1 = client.post(
            "/api/exam/proctor-event",
            json={
                "round_name": "mcq",
                "event_type": "focus_lost",
                "duration_ms": 1500,
                "visibility_state": "hidden",
                "has_focus": False,
                "page_path": "/instructions",
                "section": "instructions",
                "focused_element": "body",
                "recent_ui_action": "page_load",
            },
            headers=csrf,
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "suppressed"

        cand.exam_status = "MCQ_IN_PROGRESS"
        db.commit()

        # Clock running -> logged as active
        r2 = client.post(
            "/api/exam/proctor-event",
            json={
                "round_name": "mcq",
                "event_type": "focus_lost",
                "duration_ms": 2400,
                "visibility_state": "hidden",
                "has_focus": False,
                "page_path": "/exam/mcq",
                "section": "question_1",
                "focused_element": "body",
                "recent_ui_action": "visibility_hidden",
            },
            headers=csrf,
        )
        assert r2.status_code == 200
        assert r2.json()["status"] == "logged"

        events = db.query(TabSwitchEvent).filter(TabSwitchEvent.candidate_id == cand.id).order_by(TabSwitchEvent.id.asc()).all()
        assert len(events) == 2
        assert events[0].is_suppressed is True
        assert events[1].is_suppressed is False
        assert events[1].duration_ms == 2400
        meta = json.loads(events[1].raw_meta_json)
        assert meta["section"] == "question_1"
        assert meta["visibility_state"] == "hidden"
    finally:
        db.close()


def test_integrity_duration_weighting_and_timeline(client):
    """Short focus losses (<1s) receive low weight, suppressed events are ignored, and timeline shows durations."""
    db = SessionLocal()
    try:
        cand = _create_candidate(db, exam_status="COMPLETED")
        db.add_all(
            [
                TabSwitchEvent(candidate_id=cand.id, round_name="mcq", event_type="focus_lost", duration_ms=400, is_suppressed=False),
                TabSwitchEvent(candidate_id=cand.id, round_name="mcq", event_type="focus_lost", duration_ms=2500, is_suppressed=False),
                TabSwitchEvent(candidate_id=cand.id, round_name="coding", event_type="focus_lost", duration_ms=6500, is_suppressed=False),
                TabSwitchEvent(candidate_id=cand.id, round_name="mcq", event_type="focus_lost", duration_ms=9000, is_suppressed=True),
            ]
        )
        db.commit()

        ind = compute_integrity_indicator(db, cand.id)
        assert ind["total_events"] == 3
        assert ind["score"] == 3.25  # 0.25 + 1.0 + 2.0
        assert ind["level"] == "Low"
        assert ind["total_focus_lost_sec"] == 9.4
        assert len(ind["timeline"]) == 3
        assert ind["timeline"][1]["duration_label"] == "2.5s"
    finally:
        db.close()


def test_rapid_answer_respects_stem_length_and_auto_advance(client):
    """Short stems and auto-advance do not trigger rapid_answer; long stems answered in <3s do."""
    db = SessionLocal()
    try:
        cand = _create_candidate(db, exam_status="MCQ_IN_PROGRESS")
        from datetime import datetime, timezone
        sess = ExamSession(
            candidate_id=cand.id,
            exam_mode="fixed",
            mcq_started_at=datetime.now(timezone.utc),
            mcq_deadline_at=datetime.fromtimestamp(time.time() + 900, tz=timezone.utc),
        )
        db.add(sess)

        short_q = MCQQuestion(
            track="python",
            topic="core_syntax",
            difficulty="easy",
            primary_skill="Python",
            difficulty_level=1,
            source_type="bank",
            question_text="What is 2 + 2 in Python?",
            options_json=json.dumps(["3", "4", "5", "6"]),
            correct_index=1,
            explanation="4",
            is_active=True,
            review_status="approved",
            guard_status="passed",
        )
        long_q = MCQQuestion(
            track="python",
            topic="core_syntax",
            difficulty="medium",
            primary_skill="Python",
            difficulty_level=3,
            source_type="bank",
            question_text="Consider a Python function that mutates a default list argument across multiple invocations. What happens on the third call?",
            options_json=json.dumps(["Fresh list", "Same list reused", "TypeError", "None"]),
            correct_index=1,
            explanation="Default mutable args persist.",
            is_active=True,
            review_status="approved",
            guard_status="passed",
        )
        db.add_all([short_q, long_q])
        db.flush()

        a1 = CandidateMCQ(
            candidate_id=cand.id,
            question_id=short_q.id,
            order_index=1,
            shuffled_options_json=short_q.options_json,
            correct_index=1,
            source_type="bank",
        )
        a2 = CandidateMCQ(
            candidate_id=cand.id,
            question_id=long_q.id,
            order_index=2,
            shuffled_options_json=long_q.options_json,
            correct_index=1,
            source_type="bank",
        )
        db.add_all([a1, a2])
        db.commit()
        db.refresh(a1)
        db.refresh(a2)

        client.cookies.set("candidate_session", cand.session_token)
        csrf = get_csrf_headers(client)

        # Short question in <3s -> NO rapid_answer
        r1 = client.post("/api/mcq/answer", json={"assignment_id": a1.id, "selected_index": 1}, headers=csrf)
        assert r1.status_code == 200
        assert db.query(TabSwitchEvent).filter(TabSwitchEvent.candidate_id == cand.id, TabSwitchEvent.event_type == "rapid_answer").count() == 0

        # Long question in <3s -> YES rapid_answer
        r2 = client.post("/api/mcq/answer", json={"assignment_id": a2.id, "selected_index": 1}, headers=csrf)
        assert r2.status_code == 200
        assert db.query(TabSwitchEvent).filter(TabSwitchEvent.candidate_id == cand.id, TabSwitchEvent.event_type == "rapid_answer").count() == 1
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


def _seed_playwright_candidate(db) -> Candidate:
    cand = _create_candidate(db, exam_status="MCQ_IN_PROGRESS")
    sess = ExamSession(
        candidate_id=cand.id,
        exam_mode="fixed",
        mcq_target_count=10,
        coding_target_count=2,
        mcq_started_at=None,
        coding_started_at=None,
    )
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    sess.mcq_started_at = now
    sess.mcq_deadline_at = datetime.fromtimestamp(time.time() + 900, tz=timezone.utc)
    db.add(sess)

    mcqs = db.query(MCQQuestion).filter(MCQQuestion.track == "python", MCQQuestion.is_active.is_(True)).limit(3).all()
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
    assign_coding_problems(db, cand, target_count=2)
    return cand


def test_playwright_full_exam_zero_false_focus_events():
    """Playwright takes MCQ + Coding rounds without leaving the tab and asserts 0 focus_lost events."""
    db = SessionLocal()
    try:
        cand = _seed_playwright_candidate(db)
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

            # Round 1: MCQ
            page.goto(f"{base_url}/exam/mcq", wait_until="networkidle")
            if page.locator("#start-stage-btn").is_visible():
                page.click("#start-stage-btn")
            if page.locator("#all-questions-list").is_visible():
                page.wait_for_selector("#all-questions-list input[type='radio']")
                cards = page.locator(".mcq-all-card")
                for i in range(min(3, cards.count())):
                    cards.nth(i).locator("input[type='radio']").first.click()
                    page.wait_for_timeout(120)
            else:
                page.wait_for_selector("#options-list input[type='radio']")
                for i in range(3):
                    page.locator("#options-list input[type='radio']").first.click()
                    page.wait_for_timeout(150)
                    if i < 2:
                        page.click("#next-btn")
                        page.wait_for_timeout(150)
            page.click("#open-review-btn")
            page.wait_for_timeout(150)
            page.click("#confirm-submit-btn")
            page.wait_for_timeout(150)
            page.click("#modal-confirm-btn")
            page.wait_for_url("**/exam/coding", timeout=10000)

            # Round 2: Coding overview -> open Problem 1 -> Problem List -> Finish
            page.wait_for_selector("#coding-overview-list button")
            page.locator("#coding-overview-list button").first.click()
            page.wait_for_timeout(300)
            page.click("#back-to-list-btn")
            page.wait_for_timeout(200)
            page.click("#finish-coding-btn")
            page.wait_for_timeout(150)
            page.click("#finish-confirm-btn")
            page.wait_for_url("**/complete", timeout=10000)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3)

    db = SessionLocal()
    try:
        focus_events = (
            db.query(TabSwitchEvent)
            .filter(
                TabSwitchEvent.candidate_id == cand_id,
                TabSwitchEvent.event_type.in_(("focus_lost", "visibility_hidden", "window_blur")),
                TabSwitchEvent.is_suppressed.is_(False),
            )
            .all()
        )
        assert len(focus_events) == 0, f"Expected 0 focus events, got: {[(e.event_type, e.duration_ms, e.raw_meta_json) for e in focus_events]}"
    finally:
        db.close()


def test_playwright_real_tab_switch_logs_single_focus_lost_with_duration():
    """Playwright switches to a second tab once for >1s and asserts exactly 1 focus_lost event."""
    db = SessionLocal()
    try:
        cand = _seed_playwright_candidate(db)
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
            # Wait past the 2s startup grace period
            page.wait_for_timeout(2200)

            # Simulate real OS tab switch (fires both visibilitychange(hidden) and window.blur)
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
                Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
                document.hasFocus = () => false;
                document.dispatchEvent(new Event('visibilitychange'));
                window.dispatchEvent(new Event('blur'));
            }""")
            page.wait_for_timeout(1200)

            # Switch back to exam tab (fires visibilitychange(visible) and window.focus)
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
                Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
                document.hasFocus = () => true;
                document.dispatchEvent(new Event('visibilitychange'));
                window.dispatchEvent(new Event('focus'));
            }""")
            page.wait_for_timeout(400)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=3)

    db = SessionLocal()
    try:
        focus_events = (
            db.query(TabSwitchEvent)
            .filter(
                TabSwitchEvent.candidate_id == cand_id,
                TabSwitchEvent.event_type == "focus_lost",
                TabSwitchEvent.is_suppressed.is_(False),
            )
            .all()
        )
        assert len(focus_events) == 1, f"Expected 1 focus_lost event, got {len(focus_events)}"
        assert focus_events[0].duration_ms is not None and focus_events[0].duration_ms >= 800
    finally:
        db.close()
