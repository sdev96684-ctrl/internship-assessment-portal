"""Section 5: Pre-demo warm-up script to load active Ollama LLM and embedding models into memory."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal
from app.services.llm_client import OllamaClient
from app.services.runtime_settings import get_job_model


def main() -> int:
    db = SessionLocal()
    try:
        llm_models = {
            get_job_model("resume_parse_model", db),
            get_job_model("question_generation_model", db),
            get_job_model("verification_model", db),
            get_job_model("track_classification_model", db),
        }
        embed_model = get_job_model("embedding_model", db)
    finally:
        db.close()

    for model_name in sorted(llm_models):
        t0 = time.perf_counter()
        client = OllamaClient(model=model_name)
        client.warmup()
        print(f"Warmed LLM model '{model_name}' (keep_alive={client.keep_alive}) in {time.perf_counter() - t0:.2f}s")

    t1 = time.perf_counter()
    embed_client = OllamaClient()
    embed_client.embed_model = embed_model
    try:
        embed_client.embed("warmup")
        print(f"Warmed embedding model '{embed_model}' in {time.perf_counter() - t1:.2f}s")
    except Exception as exc:
        print(f"Warning: could not warm embedding model '{embed_model}': {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
