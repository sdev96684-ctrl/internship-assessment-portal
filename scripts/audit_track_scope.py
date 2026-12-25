"""Phase 1 read-only audit script for MCQ and coding question banks.

Inspects data/seed_mcq.json, data/seed_coding.json, and the live database
(without modifying any data) against the track scopes defined in Sections 1-4 and 7.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal
from app.models.coding import CodingProblem
from app.models.mcq import MCQQuestion


TRACK_NAMES = ("python", "data_analyst", "ai_data_science")

# Forbidden regex patterns (word-boundary or phrase checks, case-insensitive)
FORBIDDEN_PATTERNS: dict[str, list[tuple[str, str]]] = {
    "python": [
        (r"\bpandas\b", "pandas not allowed in Python track"),
        (r"\bnumpy\b", "numpy not allowed in Python track"),
        (r"\bscikit-learn\b|\bsklearn\b", "scikit-learn not allowed in Python track"),
        (r"\b(sql|sqlite|postgresql|mysql)\b", "SQL/DB not allowed in Python track"),
        (r"\b(machine learning|overfitting|underfitting|gradient descent|neural network|f1-score|roc-auc|confusion matrix)\b", "ML/AI concepts not allowed in Python track"),
        (r"\b(p-value|hypothesis test|standard deviation|correlation|quartile|iqr)\b", "Statistics formulas not allowed in Python track"),
        (r"\b(django|flask|fastapi|docker|kubernetes|javascript|html)\b", "Web/Docker/JS/HTML not allowed in Python track"),
    ],
    "data_analyst": [
        (r"\b(machine learning|neural network|gradient descent|hyperparameter|backpropagation|deep learning|mlops)\b", "ML/DL/MLOps not allowed in Data Analyst track"),
        (r"\b(scikit-learn|sklearn|random forest|k-means|logistic regression|svm|knn)\b", "ML model training not allowed in Data Analyst track"),
        (r"\b(palindrome|fibonacci|prime number)\b", "Non-data algorithm puzzle not allowed in Data Analyst track"),
        (r"\b(inheritance|polymorphism|encapsulation|__init__|oop)\b", "OOP design not allowed in Data Analyst track"),
        (r"\b(django|flask|fastapi)\b", "Web frameworks not allowed in Data Analyst track"),
    ],
    "ai_data_science": [
        (r"\b(decorator|generator|metaclass|inheritance|polymorphism|encapsulation|__init__|mro)\b", "Pure Python OOP/language trivia not allowed in AI & DS track"),
        (r"\b(palindrome|fibonacci|prime number)\b", "Non-data algorithm puzzle not allowed in AI & DS track"),
        (r"\b(django|flask|fastapi|html|css|javascript|docker|kubernetes|aws|mlops|reinforcement learning|gan|distributed training)\b", "Web/DevOps/advanced research not allowed in AI & DS track"),
    ],
}

ALLOWED_TOPICS_HINTS: dict[str, set[str]] = {
    "python": {
        "syntax", "data_types", "mutability", "data_structures", "control_flow",
        "functions", "oop", "error_handling", "files", "stdlib", "algorithms",
        "complexity", "strings", "lists", "dictionaries", "git",
    },
    "data_analyst": {
        "sql", "pandas", "statistics", "data_cleaning", "excel",
        "visualization", "reporting", "business_thinking", "numpy",
    },
    "ai_data_science": {
        "python_numpy_pandas", "numpy", "pandas", "statistics_probability",
        "statistics", "ml_fundamentals", "machine_learning", "model_evaluation",
        "ai_concepts", "nlp", "deep_learning", "data_prep", "sql",
    },
}

TRICK_OPTION_PATTERN = re.compile(
    r"\b(all of the above|none of the above|both a and b|both b and c)\b", re.IGNORECASE
)


def _check_mcq_item(item: dict, idx: int) -> list[str]:
    reasons: list[str] = []
    track = item.get("track", "")
    topic = (item.get("topic") or "").strip()
    primary_skill = (item.get("primary_skill") or "").strip()
    diff_lvl = item.get("difficulty_level")
    options = item.get("options") or []
    correct_idx = item.get("correct_index")
    text_blob = " ".join([
        item.get("question_text", ""),
        " ".join(options),
        item.get("explanation", ""),
        topic,
    ])

    if track not in TRACK_NAMES:
        reasons.append(f"invalid track '{track}'")
    if not primary_skill:
        reasons.append("missing primary_skill")
    if not topic:
        reasons.append("missing topic")
    if diff_lvl is None or not (1 <= int(diff_lvl) <= 5):
        reasons.append(f"invalid difficulty_level '{diff_lvl}'")
    elif int(diff_lvl) == 5:
        reasons.append("difficulty_level=5 too hard for intern target (1-4)")

    if len(options) != 4:
        reasons.append(f"options count={len(options)} (expected 4)")
    elif len({str(o).strip().lower() for o in options}) != 4:
        reasons.append("duplicate options")
    if correct_idx not in (0, 1, 2, 3):
        reasons.append(f"invalid correct_index '{correct_idx}'")

    for opt in options:
        if TRICK_OPTION_PATTERN.search(str(opt)):
            reasons.append(f"trick option '{opt}'")

    if track in FORBIDDEN_PATTERNS:
        for pattern, msg in FORBIDDEN_PATTERNS[track]:
            if re.search(pattern, text_blob, re.IGNORECASE):
                reasons.append(msg)

    if track == "ai_data_science" and ("sql" in topic.lower() or re.search(r"\bsql\b", text_blob, re.IGNORECASE)):
        reasons.append("INFO: SQL item in ai_data_science (minor skill; cap 1/exam)")

    return reasons


def _check_coding_item(item: dict, idx: int) -> list[str]:
    reasons: list[str] = []
    track = item.get("track", "")
    concept = (item.get("concept_tag") or "").strip()
    primary_skill = (item.get("primary_skill") or "").strip()
    diff_lvl = item.get("difficulty_level")
    hidden = item.get("hidden_cases") or []
    starter = item.get("starter_code") or ""
    text_blob = " ".join([
        item.get("title", ""),
        item.get("statement", ""),
        concept,
        starter,
    ])

    if track not in TRACK_NAMES:
        reasons.append(f"invalid track '{track}'")
    if not primary_skill:
        reasons.append("missing primary_skill")
    if not concept:
        reasons.append("missing concept_tag")
    if diff_lvl is None or not (1 <= int(diff_lvl) <= 5):
        reasons.append(f"invalid difficulty_level '{diff_lvl}'")
    if not (5 <= len(hidden) <= 8):
        reasons.append(f"hidden_cases={len(hidden)} (target 5-8)")
    if not item.get("reference_solution"):
        reasons.append("missing reference_solution")

    # Check if starter code leaks a non-trivial SQL query or completed function body
    if "select " in starter.lower() and "from " in starter.lower():
        reasons.append("starter_code leaks SQL solution")

    if track in FORBIDDEN_PATTERNS:
        for pattern, msg in FORBIDDEN_PATTERNS[track]:
            if re.search(pattern, text_blob, re.IGNORECASE):
                reasons.append(msg)

    if track == "ai_data_science" and (item.get("problem_type") == "sql" or "sql" in concept.lower()):
        reasons.append("SQL coding problem in ai_data_science (off by default per Section 4.1)")

    return reasons


def main() -> None:
    mcq_path = ROOT / "data" / "seed_mcq.json"
    coding_path = ROOT / "data" / "seed_coding.json"

    mcq_data = json.loads(mcq_path.read_text(encoding="utf-8"))
    coding_data = json.loads(coding_path.read_text(encoding="utf-8"))

    print("=== 1. SEED MCQ SUMMARY (target: 60 per track) ===")
    mcq_by_track: dict[str, list[dict]] = defaultdict(list)
    for item in mcq_data:
        mcq_by_track[item.get("track", "unknown")].append(item)

    print(f"{'Track':<18} | {'Count':>5} | {'Gap to 60':>9} | {'Topics'}")
    print("-" * 90)
    for track in TRACK_NAMES:
        items = mcq_by_track.get(track, [])
        topics = dict(Counter(i.get("topic", "?") for i in items))
        gap = max(0, 60 - len(items))
        print(f"{track:<18} | {len(items):>5} | {gap:>9} | {topics}")

    print("\n=== 2. SEED MCQ AUDIT FINDINGS ===")
    mcq_issues = []
    for idx, item in enumerate(mcq_data, 1):
        reasons = _check_mcq_item(item, idx)
        if reasons:
            mcq_issues.append((idx, item.get("track"), item.get("topic"), item.get("question_text", "")[:65], reasons))

    if not mcq_issues:
        print("No off-track or malformed MCQs found.")
    else:
        print(f"Found {len(mcq_issues)} flagged MCQ item(s):")
        print(f"{'#':>3} | {'Track':<15} | {'Topic':<22} | {'Question (truncated)':<65} | {'Reason(s)'}")
        print("-" * 145)
        for idx, tr, top, qtxt, reasons in mcq_issues:
            print(f"{idx:>3} | {str(tr):<15} | {str(top):<22} | {qtxt:<65} | {'; '.join(reasons)}")

    print("\n=== 3. SEED CODING SUMMARY (target: 15 per track) ===")
    coding_by_track: dict[str, list[dict]] = defaultdict(list)
    for item in coding_data:
        coding_by_track[item.get("track", "unknown")].append(item)

    print(f"{'Track':<18} | {'Count':>5} | {'Gap to 15':>9} | {'Categories / Concepts'}")
    print("-" * 90)
    for track in TRACK_NAMES:
        items = coding_by_track.get(track, [])
        cats = dict(Counter(f"{i.get('problem_type','python')}:{i.get('category','?')}" for i in items))
        gap = max(0, 15 - len(items))
        print(f"{track:<18} | {len(items):>5} | {gap:>9} | {cats}")

    print("\n=== 4. SEED CODING AUDIT FINDINGS ===")
    coding_issues = []
    for idx, item in enumerate(coding_data, 1):
        reasons = _check_coding_item(item, idx)
        if reasons:
            coding_issues.append((idx, item.get("track"), item.get("concept_tag"), item.get("title", "")[:45], reasons))

    print(f"Found {len(coding_issues)} flagged Coding problem(s):")
    print(f"{'#':>3} | {'Track':<15} | {'Concept':<22} | {'Title':<45} | {'Reason(s)'}")
    print("-" * 135)
    for idx, tr, con, title, reasons in coding_issues:
        print(f"{idx:>3} | {str(tr):<15} | {str(con):<22} | {title:<45} | {'; '.join(reasons)}")

    print("\n=== 5. LIVE DATABASE COUNTS (read-only) ===")
    db = SessionLocal()
    try:
        db_mcqs = db.query(MCQQuestion).all()
        db_coding = db.query(CodingProblem).all()
        print("DB MCQs by (track, source_type, review_status):", dict(Counter((q.track, q.source_type, q.review_status) for q in db_mcqs)))
        print("DB Coding by (track, problem_type):", dict(Counter((p.track, p.problem_type) for p in db_coding)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
