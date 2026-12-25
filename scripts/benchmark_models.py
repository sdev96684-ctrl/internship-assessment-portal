"""Section 3 benchmark: compare qwen2.5:3b and qwen2.5:7b (cold vs warm) across 3 resumes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.database import SessionLocal
from app.schemas.mcq import GeneratedMCQ
from app.schemas.resume import ParsedResume, ProjectItem
from app.services.question_selector import EmbeddingDeduplicator
from app.services.llm_client import OllamaClient, OllamaError
from app.services.mcq_generator import (
    MCQ_GEN_SYSTEM_PROMPT,
    _BATCH_MCQ_SCHEMA,
    _build_batched_project_mcq_prompt,
    _extract_detail_tokens,
    _get_track_skill_names,
    map_to_track_skill,
    references_resume_detail,
    tests_track_skill,
    verify_mcq_independently,
)
from app.services.resume_parser import extract_resume_text, parse_resume_with_llm
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import get_track_scope_dict, seed_track_scopes


def _ollama_ps_info(model: str) -> tuple[str, str]:
    """Return (size, processor) from `ollama ps` for `model`."""
    try:
        out = subprocess.check_output(["ollama", "ps"], text=True, timeout=10)
        for line in out.splitlines()[1:]:
            parts = line.split()
            if parts and model in parts[0]:
                # Typical columns: NAME ID SIZE PROCESSOR ...
                size = f"{parts[2]} {parts[3]}" if len(parts) > 3 and parts[3] in ("GB", "MB") else (parts[2] if len(parts) > 2 else "-")
                proc_idx = 4 if len(parts) > 4 and parts[3] in ("GB", "MB") else 3
                processor = " ".join(parts[proc_idx:proc_idx + 2]) if len(parts) > proc_idx else "-"
                return size, processor
    except Exception:
        pass
    return "-", "-"


def _unload_model(model: str) -> None:
    """Best-effort unload so the next call measures a true cold start."""
    try:
        subprocess.run(["ollama", "stop", model], capture_output=True, text=True, timeout=15)
    except Exception:
        pass


def _load_resumes(llm_parse: OllamaClient) -> list[tuple[str, str, ParsedResume]]:
    """Build the 3 benchmark resumes: real resume, normal AI/DS resume, AI/LLM resume on Python."""
    real_path = Path("uploads/resumes/candidate_9_Dev_Soni_Resume_78722629.pdf")
    if real_path.exists():
        real_text = extract_resume_text(real_path)
        real_parsed, _ = parse_resume_with_llm(real_text, client=llm_parse)
    else:
        real_parsed = ParsedResume(
            skills=["Python", "FastAPI", "SQL", "Scikit-learn"],
            projects=[ProjectItem(name="Student Portal", description="Built Python backend APIs", technologies_used=["Python", "FastAPI"], candidate_role="Intern")],
        )

    ai_ds_parsed = ParsedResume(
        skills=["Python", "Machine Learning", "RAG", "Scikit-learn", "NLP", "LLM", "Embeddings"],
        projects=[
            ProjectItem(
                name="Document Q&A with RAG",
                description="Built a Retrieval-Augmented Generation pipeline using chunking, embeddings, vector retrieval, and F1 evaluation.",
                technologies_used=["Python", "RAG", "Scikit-learn", "Embeddings"],
                candidate_role="AI Intern",
            ),
            ProjectItem(
                name="Customer Churn Classifier",
                description="Trained logistic regression and random forest models with SMOTE and ROC-AUC evaluation.",
                technologies_used=["Python", "Scikit-learn", "SMOTE"],
                candidate_role="ML Intern",
            ),
        ],
    )

    ai_py_path = Path("uploads/resumes/candidate_4_ai_resume_on_python_proxy_e328cdfa.pdf")
    if ai_py_path.exists():
        ai_py_text = extract_resume_text(ai_py_path)
        ai_py_parsed, _ = parse_resume_with_llm(ai_py_text, client=llm_parse)
    else:
        ai_py_parsed = ParsedResume(
            skills=["Python", "LangChain", "LangGraph", "FastAPI", "PostgreSQL", "Redis", "Docker"],
            projects=[
                ProjectItem(
                    name="Agentic AI Assistant",
                    description="Built Agentic AI workflows using LangChain, LangGraph, FastAPI async endpoints, PostgreSQL, Redis, and Docker.",
                    technologies_used=["Python", "LangChain", "LangGraph", "FastAPI", "PostgreSQL", "Redis", "Docker"],
                    candidate_role="Backend/AI Intern",
                )
            ],
        )

    return [
        ("real_resume_python", "python", real_parsed),
        ("normal_ai_ds", "ai_data_science", ai_ds_parsed),
        ("ai_llm_on_python", "python", ai_py_parsed),
    ]


def _run_batch_raw(model: str, prompt: str) -> tuple[dict, float, float]:
    """Call Ollama /api/generate directly to capture exact batch duration and tokens/sec."""
    s = get_settings()
    url = f"{s.ollama_base_url.rstrip('/')}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "system": MCQ_GEN_SYSTEM_PROMPT,
        "stream": False,
        "keep_alive": s.ollama_keep_alive,
        "format": _BATCH_MCQ_SCHEMA,
        "options": {"temperature": 0.1},
    }
    t0 = time.perf_counter()
    with httpx.Client(timeout=180.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
    elapsed = time.perf_counter() - t0
    data = resp.json()
    eval_count = float(data.get("eval_count") or 0)
    eval_ns = float(data.get("eval_duration") or 0)
    tok_per_s = (eval_count / (eval_ns / 1e9)) if eval_ns > 0 else 0.0
    parsed = json.loads(data.get("response", "{}"))
    return parsed, elapsed, tok_per_s


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["qwen2.5:3b", "qwen2.5:7b"])
    args = parser.parse_args()

    s = get_settings()
    models = args.models
    installed = set()
    try:
        tags = httpx.get(f"{s.ollama_base_url.rstrip('/')}/api/tags", timeout=5.0).json()
        installed = {m["name"] for m in tags.get("models", [])}
    except Exception as exc:
        print(f"ERROR: Could not reach Ollama at {s.ollama_base_url}: {exc}")
        return 1

    missing = [m for m in models if m not in installed and f"{m}:latest" not in installed]
    if missing:
        print(f"ERROR: Missing Ollama models: {missing}. Run: ollama pull {' '.join(missing)}")
        return 2

    db = SessionLocal()
    seed_skill_taxonomy(db)
    seed_track_scopes(db)

    parse_client = OllamaClient(model="qwen2.5:3b")
    resumes = _load_resumes(parse_client)

    rows: list[dict] = []
    for model in models:
        ver_llm = OllamaClient(model="qwen2.5:3b")
        for run_kind in ("cold", "warm"):
            if run_kind == "cold":
                _unload_model(model)
            for label, track, parsed in resumes:
                allowed_skills = _get_track_skill_names(db, track)
                scope = get_track_scope_dict(db, track) or {}
                allowed_topics = list(scope.get("allowed_topics", []))
                forbidden_list = (scope.get("forbidden_libraries", []) + scope.get("forbidden_topics", []))[:12]
                prompt = _build_batched_project_mcq_prompt(
                    projects=parsed.projects or [],
                    skills=parsed.skills or [],
                    track=track,
                    allowed_skills=allowed_skills,
                    allowed_topics=allowed_topics,
                    forbidden_summary=", ".join(forbidden_list),
                    count=5,
                )

                all_terms = list(parsed.skills or [])
                for p in parsed.projects or []:
                    all_terms.append(p.name)
                    all_terms.extend(p.technologies_used or [])
                detail_tokens = _extract_detail_tokens(" ".join(p.description for p in (parsed.projects or [])), extra_terms=all_terms)
                dedup = EmbeddingDeduplicator()

                rejected: dict[str, int] = {}
                accepted = 0
                batch_sec = 0.0
                tok_s = 0.0
                try:
                    raw_payload, batch_sec, tok_s = _run_batch_raw(model, prompt)
                    size, proc = _ollama_ps_info(model)
                    items = raw_payload.get("questions", []) if isinstance(raw_payload, dict) else []
                    for item in items:
                        try:
                            mcq = GeneratedMCQ.model_validate(item)
                        except Exception:
                            rejected["schema"] = rejected.get("schema", 0) + 1
                            continue
                        if not references_resume_detail(mcq.question_text, detail_tokens):
                            rejected["missing_detail"] = rejected.get("missing_detail", 0) + 1
                            continue
                        ok, _mapped, rej = tests_track_skill(mcq, allowed_skills, track, db, ver_llm)
                        if not ok:
                            rejected[rej] = rejected.get(rej, 0) + 1
                            continue
                        if dedup.is_duplicate_and_add(mcq.question_text):
                            rejected["duplicate"] = rejected.get("duplicate", 0) + 1
                            continue
                        if not verify_mcq_independently(mcq, ver_llm):
                            rejected["verification"] = rejected.get("verification", 0) + 1
                            continue
                        accepted += 1
                except Exception as exc:
                    size, proc = _ollama_ps_info(model)
                    rejected[f"error:{type(exc).__name__}"] = 1

                rows.append({
                    "model": model,
                    "state": run_kind,
                    "resume": label,
                    "track": track,
                    "batch_sec": round(batch_sec, 2),
                    "tok_s": round(tok_s, 1),
                    "accepted": f"{accepted}/5",
                    "rejected": json.dumps(rejected) if rejected else "none",
                    "size": size,
                    "processor": proc,
                })
                print(f"{model} | {run_kind:4} | {label:18} | batch={batch_sec:5.2f}s | tok/s={tok_s:5.1f} | accepted={accepted}/5 | proc={proc} | size={size} | rej={rejected}")

    db.close()

    reports_dir = Path("reports")
    reports_dir.mkdir(exist_ok=True)
    md_lines = [
        "# Model Benchmark Report",
        "",
        "| Model | State | Resume | Track | Batch (s) | Tok/s | Accepted | Size | Processor | Rejections |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | :---: | :--- | :--- | :--- |",
    ]
    for r in rows:
        md_lines.append(
            f"| {r['model']} | {r['state']} | {r['resume']} | {r['track']} | {r['batch_sec']} | {r['tok_s']} | {r['accepted']} | {r['size']} | {r['processor']} | `{r['rejected']}` |"
        )
    out_path = reports_dir / "model_benchmark.md"
    out_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nSaved benchmark report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
