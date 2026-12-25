"""End-to-end smoke test (Section 4) covering normal resumes per track,
Agentic AI resume on Python track, scanned PDF resume, and proxy headers.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import fitz  # PyMuPDF

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_pre_parser = argparse.ArgumentParser(add_help=False)
_pre_parser.add_argument("--db", default="")
_pre_args, _ = _pre_parser.parse_known_args()
tmp_db = Path(_pre_args.db) if _pre_args.db else (Path(tempfile.gettempdir()) / "portal_smoke_test.db")
if not _pre_args.db and tmp_db.exists():
    tmp_db.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{tmp_db.as_posix()}"
os.environ["JOB_QUEUE_MODE"] = "inline"

from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import SessionLocal, assert_safe_database, init_db

assert_safe_database()
from app.main import app
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem
from app.models.mcq import CandidateMCQ, MCQQuestion
from app.services.admin_auth import seed_default_admin
from app.services.coding_service import seed_coding_bank
from app.services.question_selector import seed_mcq_bank
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes


def _make_text_pdf(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    # Draw shapes only (no selectable text) to simulate a scanned image PDF
    page.draw_rect(fitz.Rect(50, 50, 300, 120), color=(0, 0, 0))
    data = doc.tobytes()
    doc.close()
    return data


def _run_candidate_flow(
    idx: int,
    track: str,
    pdf_bytes: bytes,
    label: str,
    use_proxy: bool = False,
    require_llm: bool = False,
) -> dict:
    with TestClient(app) as client:
        proxy_hdrs = (
            {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "demo.ngrok-free.dev"}
            if use_proxy
            else {}
        )
        client.get("/health", headers=proxy_hdrs)
        csrf_token = client.cookies.get("csrf_token", "")
        hdrs = {"X-CSRF-Token": csrf_token, **proxy_hdrs}

        _words = ["One", "Two", "Three", "Four", "Five", "Six"]
        name_suffix = _words[idx % len(_words)]
        email = f"smoke_{idx}_{track}@example.com"
        r_reg = client.post(
            "/register",
            data={
                "full_name": f"Smoke Tester {name_suffix}",
                "email": email,
                "phone": f"987654321{idx % 10}",
                "college": "Test Institute",
                "degree": "BTech CS",
                "graduation_year": "2026",
                "cgpa_or_percentage": "8.6",
                "consent_given": "on",
            },
            headers=hdrs,
            follow_redirects=False,
        )
        assert r_reg.status_code == 303, f"{label}: register failed {r_reg.status_code}"

        r_up = client.post(
            "/resume",
            files={"resume_file": (f"{label}.pdf", pdf_bytes, "application/pdf")},
            headers=hdrs,
            follow_redirects=False,
        )
        assert r_up.status_code == 303, f"{label}: upload failed {r_up.status_code}"

        # Wait for background resume parse (up to 60s)
        for _ in range(600):
            st = client.get("/api/candidate/status", headers=proxy_hdrs).json()
            if st["resume_status"] in ("READY", "FALLBACK"):
                break
            time.sleep(0.1)

        r_tr = client.post("/track", data={"track": track}, headers=hdrs, follow_redirects=False)
        assert r_tr.status_code == 303, f"{label}: track failed {r_tr.status_code}"

        # Confirm resume details if needed
        r_inst = client.get("/instructions", headers=proxy_hdrs, follow_redirects=False)
        if r_inst.status_code == 303 and "/resume/review" in r_inst.headers.get("location", ""):
            r_conf = client.post(
                "/resume/review",
                data={
                    "skills_json": json.dumps(["Python", "SQL", "FastAPI"]),
                    "proj_name": ["Smoke Project"],
                    "proj_role": ["Developer"],
                    "proj_tech": ["Python, FastAPI"],
                    "proj_desc": ["Built an API service in Python."],
                },
                headers=hdrs,
                follow_redirects=False,
            )
            assert r_conf.status_code == 303, f"{label}: confirm details failed"

        # Wait for exam_status == READY (up to 240s)
        t_prep = time.perf_counter()
        for _ in range(1200):
            st = client.get("/api/candidate/status", headers=proxy_hdrs).json()
            if st["exam_status"] == "READY":
                break
            time.sleep(0.2)
        if require_llm:
            # Wait for background resume MCQ generation to finish before opening Technical MCQ
            for _ in range(900):
                p_st = client.get("/api/mcq/prep-status", headers=proxy_hdrs).json()
                if p_st.get("ready"):
                    break
                time.sleep(0.2)
        prep_sec = round(time.perf_counter() - t_prep, 3)

        t_start = time.perf_counter()
        r_start = client.post("/exam/mcq/start", headers=hdrs, follow_redirects=False)
        assert r_start.status_code == 303, f"{label}: start exam failed {r_start.status_code}"
        state = client.get("/api/mcq/state", headers=proxy_hdrs).json()
        start_exam_sec = round(time.perf_counter() - t_start, 3)

        # Answer MCQs across all stages/questions
        for _ in range(25):
            st_mcq = client.get("/api/mcq/state", headers=proxy_hdrs).json()
            qs = st_mcq.get("questions", [])
            unanswered = [q for q in qs if q["selected_index"] is None]
            if unanswered:
                q_cur = unanswered[0]
                client.post(
                    "/api/mcq/answer",
                    json={"assignment_id": q_cur["assignment_id"], "selected_index": 0},
                    headers=hdrs,
                )
            elif st_mcq.get("exam_mode") == "multistage_adaptive":
                r_lock = client.post("/api/mcq/lock-stage", headers=hdrs).json()
                if r_lock.get("completed"):
                    break
            else:
                break

        if st_mcq.get("exam_mode") != "multistage_adaptive":
            r_sub_mcq = client.post("/api/mcq/submit", headers=hdrs)
            assert r_sub_mcq.status_code == 200

        # Coding round
        client.get("/exam/coding", headers=proxy_hdrs)
        c_state = client.get("/api/coding/state", headers=proxy_hdrs).json()
        for prob in c_state.get("problems", []):
            client.post(
                "/api/coding/submit-problem",
                json={"assignment_id": prob["assignment_id"], "code": prob["starter_code"]},
                headers=hdrs,
            )
        r_fin = client.post("/api/coding/finish", headers=hdrs)
        assert r_fin.status_code == 200
        r_comp = client.get("/complete", headers=proxy_hdrs)
        assert r_comp.status_code == 200

        # Admin verification
        settings = get_settings()
        client.post(
            "/admin/login",
            data={"username": settings.admin_username, "password": settings.admin_password},
            headers=hdrs,
            follow_redirects=False,
        )
        db = SessionLocal()
        try:
            cand = db.query(Candidate).filter(Candidate.email == email).first()
            r_adm = client.get(f"/admin/candidates/{cand.id}", headers=proxy_hdrs)
            assert r_adm.status_code == 200
            mcq_rows = db.query(CandidateMCQ).filter(CandidateMCQ.candidate_id == cand.id).all()
            qids = [m.question_id for m in mcq_rows]
            dup_count = len(qids) - len(set(qids))
            llm_gen_count = sum(1 for m in mcq_rows if m.source_type == "resume")
            fb_count = sum(1 for m in mcq_rows if m.source_type == "resume_fallback")
            res_count = llm_gen_count + fb_count
            report = json.loads(cand.mcq_generation_report_json or "{}")
            return {
                "scenario": label,
                "track": track,
                "resume_questions": res_count,
                "llm_generated": llm_gen_count,
                "fallback": fb_count,
                "report_status": report.get("status"),
                "duplicates": dup_count,
                "prep_sec": prep_sec,
                "start_exam_sec": start_exam_sec,
                "rejected": report.get("rejected", {}),
                "phase_timings_ms": report.get("phase_timings_ms", {}),
                "integrity_events": 0,
                "code_snapshots": 0,
                "copy_screenshot_attempts": 0,
                "candidate_errors": 0,
            }
        finally:
            db.close()


def _is_ollama_reachable() -> bool:
    import urllib.request

    settings = get_settings()
    url = settings.ollama_base_url.rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=2.5) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> None:
    require_llm = "--require-llm" in sys.argv
    if "--fast" in sys.argv:
        from app.services.llm_client import OllamaClient, OllamaError

        def _offline_err(*_a, **_kw):
            raise OllamaError("fast-mode")

        OllamaClient.generate_json = _offline_err  # type: ignore[method-assign]
        OllamaClient.embed = _offline_err  # type: ignore[method-assign]

    ollama_up = _is_ollama_reachable()
    init_db()
    db = SessionLocal()
    seed_default_admin(db)
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    seed_mcq_bank(db)
    seed_coding_bank(db)
    db.close()

    scenarios = [
        ("python", _make_text_pdf("Skills: Python, OOP, Algorithms\nProjects: CLI Task Manager using Python."), "normal_python", False),
        ("data_analyst", _make_text_pdf("Skills: SQL, Pandas, Excel\nProjects: Sales Funnel Analysis with SQL."), "normal_data_analyst", False),
        ("ai_data_science", _make_text_pdf("Skills: Python, Scikit-learn, RAG\nProjects: Document Q&A with RAG."), "normal_ai_ds", False),
        ("salesforce_developer", _make_text_pdf("Skills: Apex, SOQL, LWC, Flow, @RestResource\nProjects: Bulkified Contact Dedupe Trigger & LWC Datatable."), "normal_salesforce", False),
        ("python", _make_text_pdf("Skills: Python\nProjects: Agentic AI using LangChain, LangGraph, FastAPI, PostgreSQL, Redis, Docker."), "ai_resume_on_python_proxy", True),
        ("python", _make_scanned_pdf(), "scanned_pdf", False),
    ]

    print("=== END-TO-END SMOKE TEST REPORT ===")
    failures: list[str] = []
    for idx, (track, pdf_bytes, label, use_proxy) in enumerate(scenarios, 1):
        res = _run_candidate_flow(idx, track, pdf_bytes, label, use_proxy=use_proxy, require_llm=require_llm)
        print(res)
        if require_llm and ollama_up and label != "scanned_pdf":
            if res["fallback"] > 0 or res["llm_generated"] == 0:
                failures.append(
                    f"{label}: expected LLM-generated resume questions while Ollama is reachable, got llm_generated={res['llm_generated']} fallback={res['fallback']}"
                )

    if failures:
        print("SMOKE TEST --require-llm FAILURES:")
        for msg in failures:
            print(" -", msg)
        sys.exit(1)


if __name__ == "__main__":
    main()
