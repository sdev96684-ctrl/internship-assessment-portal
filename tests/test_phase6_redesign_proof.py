"""Phase 6 proof: 5,000-candidate p95 < 300ms, 5-width Playwright responsive + axe-core a11y."""

from __future__ import annotations

import csv
import io
import random
import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

from app.database import SessionLocal
from app.main import app
from app.models.candidate import Candidate
from app.models.exam import ExamSession
from app.services.admin_view import build_candidate_detail_view
from app.services.candidate_list_service import build_candidates_csv, query_candidate_rows
from app.services.dashboard_view import build_dashboard_view, invalidate_dashboard_cache
from tests.conftest import get_csrf_headers


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_5000_candidate_dashboard_and_list_p95_under_300ms(client):
    db = SessionLocal()
    try:
        cands = [
            Candidate(
                full_name=f"Perf Cand {i}",
                email=f"perf{i}@example.com",
                phone=f"98000{i:05d}",
                college="NIT",
                degree="BTech",
                graduation_year=2026,
                cgpa_or_percentage="8.0",
                consent_given=True,
                track="python" if i % 3 == 0 else ("data_analyst" if i % 3 == 1 else "ai_data_science"),
                exam_status="COMPLETED",
                admin_status="SHORTLISTED" if i % 5 == 0 else "PENDING",
                session_token=f"tok_perf_{i}",
            )
            for i in range(5000)
        ]
        db.bulk_save_objects(cands, return_defaults=True)
        db.commit()

        sessions = [
            ExamSession(
                candidate_id=c.id,
                aptitude_score=4,
                aptitude_total=5,
                mcq_total_score=8,
                mcq_total_questions=10,
                coding_score_percent=80.0,
                theory_score=18.0,
                theory_max_score=25.0,
                theory_grading_status="graded",
            )
            for c in cands
        ]
        db.bulk_save_objects(sessions)
        db.commit()
    finally:
        db.close()

    headers = get_csrf_headers(client)
    client.post("/admin/login", data={"username": "admin", "password": "admin12345"}, headers=headers)
    invalidate_dashboard_cache()

    # Warm once, then time 20 requests each
    assert client.get("/admin").status_code == 200
    assert client.get("/admin/candidates").status_code == 200

    dash_times_ms: list[float] = []
    list_times_ms: list[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        r_d = client.get("/admin")
        dash_times_ms.append((time.perf_counter() - t0) * 1000.0)
        assert r_d.status_code == 200

        t1 = time.perf_counter()
        r_l = client.get("/admin/candidates?page=1")
        list_times_ms.append((time.perf_counter() - t1) * 1000.0)
        assert r_l.status_code == 200

    dash_p95 = sorted(dash_times_ms)[int(len(dash_times_ms) * 0.95) - 1]
    list_p95 = sorted(list_times_ms)[int(len(list_times_ms) * 0.95) - 1]
    assert dash_p95 < 300.0, f"Dashboard p95 {dash_p95:.1f}ms >= 300ms"
    assert list_p95 < 300.0, f"Candidate list p95 {list_p95:.1f}ms >= 300ms"


def test_playwright_5_widths_axe_accessibility_and_keyboard(client):
    db = SessionLocal()
    try:
        cand = Candidate(
            full_name="A11y Tester",
            email="a11y@example.com",
            phone="9777777777",
            college="IIIT",
            degree="BTech",
            graduation_year=2026,
            cgpa_or_percentage="8.7",
            consent_given=True,
            track="python",
            exam_status="COMPLETED",
            admin_status="PENDING",
            session_token="tok_p6_a11y",
        )
        db.add(cand)
        db.commit()
        db.refresh(cand)
        db.add(
            ExamSession(
                candidate_id=cand.id,
                aptitude_score=4,
                aptitude_total=5,
                mcq_total_score=8,
                mcq_total_questions=10,
                coding_score_percent=85.0,
                theory_score=18.0,
                theory_max_score=25.0,
                theory_grading_status="graded",
            )
        )
        db.commit()
        cid = cand.id
    finally:
        db.close()

    axe_js = (Path(__file__).resolve().parent.parent / "app" / "static" / "vendor" / "axe.min.js").read_text(encoding="utf-8")
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        except OSError:
            time.sleep(0.2)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width in (1440, 1280, 1024, 768, 390):
                height = 900 if width >= 1024 else 844
                ctx = browser.new_context(
                    viewport={"width": width, "height": height},
                    reduced_motion="reduce" if width == 390 else "no-preference",
                )
                page = ctx.new_page()
                console_errors: list[str] = []
                failed_reqs: list[str] = []
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("response", lambda r: failed_reqs.append(f"{r.status} {r.url}") if r.status >= 400 else None)

                page.goto(f"http://127.0.0.1:{port}/admin/login", wait_until="networkidle")
                overflow_login = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                assert not overflow_login, f"Horizontal overflow on /admin/login at width {width}"
                if width in (1440, 390):
                    page.add_script_tag(content=axe_js)
                    v_login = page.evaluate(
                        """async () => {
                          const res = await axe.run({ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] } });
                          return res.violations.filter(v => v.impact === 'serious' || v.impact === 'critical')
                            .map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length }));
                        }"""
                    )
                    assert not v_login, f"Axe violations on /admin/login at {width}: {v_login}"

                page.fill('input[name="username"]', "admin")
                page.fill('input[name="password"]', "admin12345")
                page.click('button[type="submit"]')
                page.wait_for_url(f"http://127.0.0.1:{port}/admin**")

                all_routes = (
                    "/admin",
                    "/admin/candidates",
                    f"/admin/candidates/{cid}/overview",
                    f"/admin/candidates/{cid}/scores",
                    f"/admin/candidates/{cid}/skills",
                    f"/admin/candidates/{cid}/code",
                    f"/admin/candidates/{cid}/integrity",
                    f"/admin/candidates/{cid}/resume",
                    f"/admin/candidates/{cid}/notes",
                    "/admin/analytics",
                    "/admin/questions",
                    "/admin/guard",
                    "/admin/skills",
                    "/admin/jobs",
                    "/admin/settings",
                    "/admin/help",
                    "/admin/_styleguide",
                )
                for route in all_routes:
                    page.goto(f"http://127.0.0.1:{port}{route}", wait_until="networkidle")
                    overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
                    assert not overflow, f"Horizontal overflow on {route} at width {width}"

                    if width in (1440, 390):
                        page.add_script_tag(content=axe_js)
                        violations = page.evaluate(
                            """async () => {
                              const res = await axe.run({ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] } });
                              return res.violations.filter(v => v.impact === 'serious' || v.impact === 'critical')
                                .map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length }));
                            }"""
                        )
                        assert not violations, f"Axe violations on {route} at {width}: {violations}"

                # Keyboard Tab reaches interactive control
                page.goto(f"http://127.0.0.1:{port}/admin", wait_until="networkidle")
                page.keyboard.press("Tab")
                focused_tag = page.evaluate("document.activeElement ? document.activeElement.tagName : ''")
                assert focused_tag in ("A", "BUTTON", "INPUT", "SELECT"), f"Unexpected focus tag: {focused_tag}"

                assert not console_errors, f"Console errors at {width}: {console_errors}"
                assert not failed_reqs, f"Failed requests at {width}: {failed_reqs}"
                ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        t.join(timeout=3)


def test_200_random_candidates_reconcile_list_detail_csv_and_dashboard(client):
    rng = random.Random(20261218)
    tracks = ("python", "data_analyst", "ai_data_science")
    admin_statuses = ("PENDING", "SHORTLISTED", "ON_HOLD", "REJECTED")
    db = SessionLocal()
    try:
        cands = []
        for i in range(200):
            c = Candidate(
                full_name=f"Recon Cand {i}",
                email=f"recon{i}@example.com",
                phone=f"99100{i:05d}",
                college="NIT",
                degree="BTech",
                graduation_year=2026,
                cgpa_or_percentage="8.2",
                consent_given=True,
                track=rng.choice(tracks),
                exam_status="COMPLETED" if rng.random() > 0.15 else "MCQ_IN_PROGRESS",
                admin_status=rng.choice(admin_statuses),
                is_synthetic=(i % 25 == 0),
                session_token=f"tok_recon_{i}",
            )
            cands.append(c)
        db.bulk_save_objects(cands, return_defaults=True)
        db.commit()

        sessions = [
            ExamSession(
                candidate_id=c.id,
                aptitude_score=rng.randint(0, 5),
                aptitude_total=5,
                mcq_total_score=rng.randint(0, 10),
                mcq_total_questions=10,
                coding_score_percent=round(rng.uniform(0.0, 100.0), 1),
                theory_score=round(rng.uniform(0.0, 25.0), 2),
                theory_max_score=25.0,
                theory_grading_status=rng.choice(("graded", "pending", "needs_review")),
            )
            for c in cands
        ]
        db.bulk_save_objects(sessions)
        db.commit()

        invalidate_dashboard_cache()
        dash = build_dashboard_view(db, period_days=30, use_cache=False)
        list_res = query_candidate_rows(db)
        rows = list_res["rows"]
        chips = list_res["chip_counts"]

        # Dashboard totals == list chip counts (both exclude is_synthetic)
        assert dash.kpis.total_candidates == chips["all"]
        assert dash.kpis.completed_assessments == chips["completed"]
        assert dash.kpis.shortlisted_count == chips["shortlisted"]

        # CSV rows == List rows == Detail view weighted_total for every candidate
        csv_text = build_candidates_csv(rows)
        csv_by_id = {int(r["ID"]): r for r in csv.DictReader(io.StringIO(csv_text))}
        assert len(csv_by_id) == len(rows)

        for r in rows:
            cand = r["candidate"]
            sess = r["session"]
            vm = r["vm"]
            detail = build_candidate_detail_view(
                db,
                cand,
                sess,
                mcq_rows=[],
                mcq_gen_report=None,
                resume_confidence_raw=None,
                job_models={},
                ollama_reachable=False,
            )
            assert vm.weighted_total == detail.scores.weighted_total
            assert float(csv_by_id[cand.id]["Overall Score (%)"]) == vm.weighted_total
    finally:
        db.close()
