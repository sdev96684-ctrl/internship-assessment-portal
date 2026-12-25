"""Phase 3 benchmark: 3 reportlab resumes x 5 real Ollama generation runs with 150s lazy budget."""

from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_BENCH_DB = Path(tempfile.gettempdir()) / "portal_phase3_sf_bench.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_BENCH_DB.as_posix()}"

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.database import SessionLocal, assert_safe_database, init_db
from app.services.mcq_generator import generate_resume_mcqs
from app.services.llm_client import OllamaClient
from app.services.question_selector import EmbeddingDeduplicator
from app.services.resume_parser import extract_resume_text, parse_resume_with_llm
from app.services.runtime_settings import get_runtime_setting, seed_runtime_settings
from app.services.track_scope_service import seed_track_scopes

assert_safe_database()
init_db()


def _write_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    y = 750
    for line in lines:
        c.drawString(50, y, line)
        y -= 16
        if y < 60:
            c.showPage()
            y = 750
    c.save()


def build_resumes(out_dir: Path) -> dict[str, Path]:
    sf_lines = [
        "Aarav Mehta - Salesforce Developer Intern",
        "Email: aarav.sf@example.com | GitHub: github.com/aaravsf",
        "Skills: Apex, SOQL, SOSL, Lightning Web Components (LWC), Salesforce Flow,",
        "Trigger Frameworks, REST API, @RestResource, Git, SFDX, Salesforce CLI, CRM",
        "",
        "Project 1: Bulk-Safe Lead & Contact Deduplication Trigger (Apex, SOQL)",
        "- Built a before insert/update Apex trigger on Contact preventing duplicate emails",
        "  using a Set<String> and one SOQL query outside the loop plus in-batch checking.",
        "- Added 88% unit test coverage using Test.startTest() and Assert statements.",
        "",
        "Project 2: Account Case Summary LWC & External REST Integration (LWC, Apex REST)",
        "- Created a Lightning Web Component using @wire Apex and CustomEvent communication",
        "  with search, pagination, and loading spinners.",
        "- Exposed an @RestResource @HttpPost endpoint returning 201 and 400 status codes.",
        "- Automated Lead assignment notifications using Record-Triggered After-Save Flow.",
    ]
    py_lines = [
        "Riya Kapoor - Backend Python & REST Developer",
        "Email: riya.py@example.com | GitHub: github.com/riyapy",
        "Skills: Python, FastAPI, REST API, SQL, SQLite, PostgreSQL, Git, Docker, Pytest",
        "",
        "Project 1: Customer Order & Webhook REST Service (Python, FastAPI, SQL)",
        "- Built RESTful POST/GET endpoints validating JSON payloads with Pydantic and",
        "  returning structured HTTP 201/400/404 responses.",
        "- Wrote parameterized SQL queries with LEFT JOIN and GROUP BY for order analytics.",
        "",
        "Project 2: Deduplicated CSV Importer CLI (Python, Set, Dict, Unit Tests)",
        "- Implemented batch email deduplication using Python sets and dictionaries to",
        "  process 50,000 rows in memory with O(1) lookups and pytest coverage.",
    ]
    sf_pdf = out_dir / "sf_normal_resume.pdf"
    py_pdf = out_dir / "py_rest_resume.pdf"
    _write_pdf(sf_pdf, sf_lines)
    _write_pdf(py_pdf, py_lines)
    return {
        "sf_normal": sf_pdf,
        "py_rest": py_pdf,
    }


def main() -> int:
    out_dir = Path(tempfile.gettempdir()) / "sf_phase3_resumes"
    pdfs = build_resumes(out_dir)

    db = SessionLocal()
    try:
        seed_runtime_settings(db)
        seed_track_scopes(db)
        budget = float(get_runtime_setting(db, "resume_mcq_background_budget_seconds", 150.0) or 150.0)
        client = OllamaClient()
        # Warm models
        print("Warming Ollama models...")
        client.embed("Salesforce Apex trigger warmup")
        client.generate_json(
            prompt='Return {"ok": true}',
            system="Return valid JSON only.",
        )

        scenarios = [
            ("sf_normal_on_salesforce", pdfs["sf_normal"], "salesforce_developer"),
            ("py_rest_on_salesforce", pdfs["py_rest"], "salesforce_developer"),
            ("sf_normal_on_python", pdfs["sf_normal"], "python"),
        ]

        parsed_cache = {}
        for name, pdf_path, track in scenarios:
            if pdf_path not in parsed_cache:
                raw_text = extract_resume_text(pdf_path)
                parsed_obj, _ = parse_resume_with_llm(raw_text, client=client)
                assert parsed_obj is not None, f"Failed to parse {pdf_path}"
                parsed_cache[pdf_path] = parsed_obj
            parsed = parsed_cache[pdf_path]

            accepted_counts: list[int] = []
            times: list[float] = []
            agg_reasons: dict[str, int] = {}

            for run_idx in range(1, 6):
                dedup = EmbeddingDeduplicator(ephemeral=True)
                stats: dict = {}
                t0 = time.perf_counter()
                mcqs = generate_resume_mcqs(
                    parsed_resume=parsed,
                    track=track,
                    target_count=5,
                    client=client,
                    is_duplicate_fn=dedup.is_duplicate_and_add,
                    db=db,
                    stats_out=stats,
                    budget_seconds=budget,
                )
                dt = time.perf_counter() - t0
                accepted_counts.append(len(mcqs))
                times.append(dt)
                reasons = stats.get("rejection_reasons") or {}
                for k, v in reasons.items():
                    agg_reasons[k] = agg_reasons.get(k, 0) + int(v)
                print(f"[{name}] run {run_idx}/5: accepted={len(mcqs)}/5 time={dt:.1f}s reasons={reasons}")

            print(
                f"SUMMARY {name}: median_accepted={statistics.median(accepted_counts):.1f}/5 "
                f"counts={accepted_counts} median_time={statistics.median(times):.1f}s "
                f"agg_rejections={agg_reasons}"
            )
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
