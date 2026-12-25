"""Canary script for AI resume-question generation (3 fixture resumes, real Ollama).

Exits 0 if median accepted >= --min-median on every fixture resume,
1 if any fixture falls below target, and 2 if Ollama is unreachable.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import urllib.request
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

_pre_p = argparse.ArgumentParser(add_help=False)
_pre_p.add_argument("--db", default="")
_pre_a, _ = _pre_p.parse_known_args()
_canary_db = Path(_pre_a.db) if _pre_a.db else (Path(tempfile.gettempdir()) / "portal_canary_resume_questions.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_canary_db.as_posix()}"


FIXTURE_RESUMES: list[dict[str, object]] = [
    {
        "name": "python_backend",
        "track": "python",
        "parsed": {
            "skills": ["Python", "FastAPI", "SQLite", "pytest", "Git"],
            "projects": [
                {
                    "name": "URL Shortener API",
                    "description": "Built a FastAPI REST service storing short codes in SQLite with rate limiting and pytest unit tests.",
                    "technologies": ["Python", "FastAPI", "SQLite", "pytest"],
                }
            ],
        },
    },
    {
        "name": "ai_data_science",
        "track": "ai_data_science",
        "parsed": {
            "skills": ["Python", "pandas", "scikit-learn", "NLP", "SQL"],
            "projects": [
                {
                    "name": "Customer Churn Predictor",
                    "description": "Trained Logistic Regression and Random Forest models on churn data using stratified cross-validation and F1 score.",
                    "technologies": ["Python", "pandas", "scikit-learn"],
                }
            ],
        },
    },
    {
        "name": "salesforce_developer",
        "track": "salesforce_developer",
        "parsed": {
            "skills": ["Apex", "SOQL", "LWC", "Flow", "REST API"],
            "projects": [
                {
                    "name": "Lead Deduplication Trigger",
                    "description": "Wrote a bulkified before-insert Apex trigger using Sets and Maps to prevent duplicate Lead emails without SOQL in loops.",
                    "technologies": ["Apex", "SOQL", "Salesforce"],
                }
            ],
        },
    },
    {
        "name": "dotnet_backend",
        "track": "dotnet_developer",
        "parsed": {
            "skills": ["C#", "ASP.NET Core", "LINQ", "EF Core", "SQL Server"],
            "projects": [
                {
                    "name": "Order Processing Web API",
                    "description": "Built an async ASP.NET Core Web API using EF Core with AsNoTracking, scoped DbContext DI, and LINQ aggregations.",
                    "technologies": ["C#", "ASP.NET Core", "EF Core", "LINQ"],
                }
            ],
        },
    },
]


def _ollama_reachable(base_url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/api/tags", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Canary check for AI resume-question generation.")
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--db", default="", help="Optional isolated SQLite DB path")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--target", type=int, default=6)
    parser.add_argument("--min-median", type=float, default=3.0)
    args = parser.parse_args()

    if not _ollama_reachable(args.ollama_url):
        print(f"UNREACHABLE: Ollama at {args.ollama_url} did not respond. Canary skipped (exit 2).")
        return 2

    from app.database import SessionLocal, assert_safe_database, init_db
    from app.schemas.resume import ParsedResume
    from app.services.mcq_generator import generate_resume_mcqs
    from app.services.track_scope_service import seed_track_scopes

    assert_safe_database()
    init_db()

    failed = False
    print(f"Running resume-question canary (runs={args.runs}, target={args.target}, min_median={args.min_median})")
    with SessionLocal() as db:
        seed_track_scopes(db)
        for fx in FIXTURE_RESUMES:
            counts: list[int] = []
            last_stats: dict = {}
            parsed = ParsedResume(**fx["parsed"])  # type: ignore[arg-type]
            for _ in range(args.runs):
                stats: dict = {}
                accepted = generate_resume_mcqs(
                    parsed_resume=parsed,
                    track=str(fx["track"]),
                    target_count=args.target,
                    db=db,
                    stats_out=stats,
                    budget_seconds=150.0,
                )
                counts.append(len(accepted))
                last_stats = stats
            med = float(statistics.median(counts))
            status = "PASS" if med >= args.min_median else "FAIL"
            if med < args.min_median:
                failed = True
            rej = last_stats.get("rejected") or {}
            print(f"  {fx['name']} ({fx['track']}): counts={counts}, median={med:.1f}/{args.target} [{status}] rejected={rej}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
