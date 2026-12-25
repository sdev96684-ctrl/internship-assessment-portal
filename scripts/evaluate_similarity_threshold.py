"""
Evaluate similarity thresholds on labelled duplicate/non-duplicate question pairs
using Ollama nomic-embed-text embeddings (with lexical fallback if offline).

Usage:
    python scripts/evaluate_similarity_threshold.py
"""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.llm_client import OllamaClient, OllamaError  # noqa: E402


def cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def jaccard_sim(a: str, b: str) -> float:
    ta = set(a.lower().split())
    tb = set(b.lower().split())
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def main() -> None:
    pairs_path = Path(__file__).resolve().parent.parent / "data" / "duplicate_eval_pairs.json"
    pairs = json.loads(pairs_path.read_text(encoding="utf-8"))

    client = OllamaClient()
    scores: list[tuple[float, bool]] = []
    used_embeddings = True

    try:
        for p in pairs:
            v1 = client.embed(p["q1"])
            v2 = client.embed(p["q2"])
            scores.append((cosine_sim(v1, v2), bool(p["is_duplicate"])))
    except OllamaError as exc:
        print(f"Ollama embeddings unavailable ({exc}); using Jaccard fallback.")
        used_embeddings = False
        scores = [(jaccard_sim(p["q1"], p["q2"]), bool(p["is_duplicate"])) for p in pairs]

    mode = "nomic-embed-text cosine" if used_embeddings else "Jaccard fallback"
    print(f"Evaluated {len(scores)} pairs using: {mode}")
    print(f"{'Threshold':>10} | {'Precision':>9} | {'Recall':>8} | {'F1':>8}")
    print("-" * 44)

    best_t = 0.85
    best_f1 = -1.0

    for t in [0.65, 0.70, 0.75, 0.78, 0.80, 0.82, 0.85, 0.88, 0.90]:
        tp = sum(1 for s, label in scores if s >= t and label)
        fp = sum(1 for s, label in scores if s >= t and not label)
        fn = sum(1 for s, label in scores if s < t and label)

        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

        print(f"{t:>10.2f} | {precision:>9.3f} | {recall:>8.3f} | {f1:>8.3f}")
        if f1 > best_f1:
            best_f1 = f1
            best_t = t

    print(f"\nRecommended threshold: {best_t:.2f} (F1={best_f1:.3f})")


if __name__ == "__main__":
    main()
