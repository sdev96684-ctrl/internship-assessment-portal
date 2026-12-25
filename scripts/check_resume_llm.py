"""Diagnostic CLI: test real Ollama resume parsing & MCQ generation with per-attempt validator trace."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError

from app.database import SessionLocal, init_db
from app.schemas.mcq import GeneratedMCQ
from app.services.llm_client import OllamaClient, OllamaError
from app.services.mcq_generator import (
    MCQ_GEN_SYSTEM_PROMPT,
    _build_project_mcq_prompt,
    _build_skill_mcq_prompt,
    _extract_detail_tokens,
    _get_track_skill_names,
    check_mcq_ambiguity,
    map_to_track_skill,
    references_resume_detail,
    verify_mcq_independently,
)
from app.services.question_selector import EmbeddingDeduplicator
from app.services.resume_parser import extract_resume_text, parse_resume_with_llm
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_guard import check_mcq_guard, get_track_scope_dict
from app.services.track_scope_service import seed_track_scopes


def run_check(resume_path: Path, track: str, target_count: int = 5) -> int:
    init_db()
    db = SessionLocal()
    seed_skill_taxonomy(db)
    seed_track_scopes(db)

    t0 = time.perf_counter()
    text = extract_resume_text(resume_path)
    print(f"[1] Text extraction: {len(text)} chars, elapsed={time.perf_counter()-t0:.2f}s")

    llm = OllamaClient()
    t1 = time.perf_counter()
    parsed, status = parse_resume_with_llm(text, client=llm)
    print(f"[2] Resume parse: status={status}, elapsed={time.perf_counter()-t1:.2f}s")
    print(f"    Skills ({len(parsed.skills)}): {parsed.skills}")
    print(f"    Projects ({len(parsed.projects)}): {[p.name for p in parsed.projects]}")

    from app.services.mcq_generator import generate_resume_mcqs

    dedup = EmbeddingDeduplicator()
    raw_calls: list[dict] = []
    orig_generate_json = llm.generate_json

    def _logged_generate_json(prompt: str, system: str | None = None, response_format=None, temperature: float = 0.1):
        t_c = time.perf_counter()
        out = orig_generate_json(prompt=prompt, system=system, response_format=response_format, temperature=temperature)
        raw_calls.append({
            "elapsed": round(time.perf_counter() - t_c, 2),
            "is_batch": isinstance(out, dict) and "questions" in out,
            "raw_preview": json.dumps(out, ensure_ascii=True)[:500],
            "count": len(out["questions"]) if isinstance(out, dict) and isinstance(out.get("questions"), list) else 1,
        })
        return out

    llm.generate_json = _logged_generate_json  # type: ignore[method-assign]

    stats: dict = {}
    t_gen = time.perf_counter()
    accepted_mcqs = generate_resume_mcqs(
        parsed_resume=parsed,
        track=track,
        target_count=target_count,
        client=llm,
        is_duplicate_fn=dedup.is_duplicate_and_add,
        db=db,
        stats_out=stats,
    )
    gen_elapsed = time.perf_counter() - t_gen

    for idx, call in enumerate(raw_calls, 1):
        print(f"\nLLM Call {idx} | batch={call['is_batch']} (items={call['count']}) | time={call['elapsed']:.2f}s | parse_ok=True")
        print(f"  raw[0:500]: {call['raw_preview']}")

    for idx, mcq in enumerate(accepted_mcqs, 1):
        print(f"\nAccepted MCQ {idx} [{mcq.primary_skill}]: {mcq.question_text[:120]}")

    fb_needed = max(0, target_count - len(accepted_mcqs))
    print(f"\n[3] Generation stats (elapsed={gen_elapsed:.2f}s): {stats}")
    print(f"FINAL SUMMARY: track={track} | resume_generated={len(accepted_mcqs)}/{target_count} | resume_linked_bank_needed={fb_needed}")
    db.close()
    return len(accepted_mcqs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", required=True, help="Path to resume PDF/DOCX")
    parser.add_argument("--track", required=True, choices=["python", "data_analyst", "ai_data_science"])
    parser.add_argument("--target", type=int, default=5)
    args = parser.parse_args()
    run_check(Path(args.resume), args.track, args.target)
