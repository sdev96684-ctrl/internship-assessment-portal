"""Phase 4 script: fix/re-tag existing seed banks, generate missing items via Ollama,
run Track Guard + deduplication on every item, and queue generated items for human review.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal, init_db
from app.models.coding import CodingProblem
from app.models.mcq import MCQQuestion
from app.schemas.mcq import GeneratedMCQ
from app.services.coding_service import seed_coding_bank
from app.services.llm_client import OllamaClient, OllamaError
from app.services.question_selector import EmbeddingDeduplicator, seed_mcq_bank
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_guard import (
    check_coding_rules_and_keywords,
    check_mcq_rules_and_keywords,
    normalize_topic,
    verify_track_with_llm,
)
from app.services.track_scope_service import get_track_scope_dict, seed_track_scopes

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)

REFERENCE_SOLUTIONS: dict[str, str] = {
    "First Non-Repeating Character": (
        "import sys\nfrom collections import Counter\n\n"
        "def first_unique_index(s: str) -> int:\n"
        "    counts = Counter(s)\n"
        "    for i, ch in enumerate(s):\n"
        "        if counts[ch] == 1:\n"
        "            return i\n"
        "    return -1\n\n"
        "if __name__ == '__main__':\n"
        "    print(first_unique_index(sys.stdin.read().strip()))\n"
    ),
    "Group Anagrams Count": (
        "import sys\nfrom collections import Counter\n\n"
        "def max_anagram_group(words: list[str]) -> int:\n"
        "    if not words:\n"
        "        return 0\n"
        "    return max(Counter(''.join(sorted(w)) for w in words).values())\n\n"
        "if __name__ == '__main__':\n"
        "    print(max_anagram_group(sys.stdin.read().strip().split()))\n"
    ),
    "Pair Sum Check": (
        "import sys\n\n"
        "def has_pair_sum(target: int, nums: list[int]) -> str:\n"
        "    seen = set()\n"
        "    for x in nums:\n"
        "        if target - x in seen:\n"
        "            return 'YES'\n"
        "        seen.add(x)\n"
        "    return 'NO'\n\n"
        "if __name__ == '__main__':\n"
        "    lines = sys.stdin.read().strip().splitlines()\n"
        "    target = int(lines[0])\n"
        "    nums = list(map(int, lines[1].split())) if len(lines) > 1 and lines[1].strip() else []\n"
        "    print(has_pair_sum(target, nums))\n"
    ),
    "Top Revenue Category": (
        "import sys, io, pandas as pd\n\n"
        "df = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n"
        "grouped = df.groupby('category')['revenue'].sum()\n"
        "top_cat = sorted(grouped.items(), key=lambda x: (-x[1], x[0]))[0]\n"
        "print(f'{top_cat[0]},{int(top_cat[1]) if float(top_cat[1]).is_integer() else round(top_cat[1], 2)}')\n"
    ),
    "Clean Missing Scores and Compute Mean": (
        "import sys, io, pandas as pd\n\n"
        "df = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n"
        "df['score'] = pd.to_numeric(df['score'], errors='coerce')\n"
        "print(f\"{df['score'].dropna().mean():.2f}\")\n"
    ),
    "Count Active High-Value Customers": (
        "import sys, io, pandas as pd\n\n"
        "df = pd.read_csv(io.StringIO(sys.stdin.read().strip()))\n"
        "cnt = int(((df['status'] == 'active') & (df['spend'] >= 500)).sum())\n"
        "print(cnt)\n"
    ),
    "Min-Max Feature Normalization": (
        "import sys\n\n"
        "vals = list(map(float, sys.stdin.read().strip().split()))\n"
        "mn, mx = min(vals), max(vals)\n"
        "if mx == mn:\n"
        "    out = [0.0 for _ in vals]\n"
        "else:\n"
        "    out = [(v - mn) / (mx - mn) for v in vals]\n"
        "print(' '.join(f'{v:.2f}' for v in out))\n"
    ),
    "Count IQR Outliers": (
        "import sys, numpy as np\n\n"
        "vals = np.array(list(map(float, sys.stdin.read().strip().split())))\n"
        "q1, q3 = np.percentile(vals, [25, 75])\n"
        "iqr = q3 - q1\n"
        "print(int(((vals < q1 - 1.5 * iqr) | (vals > q3 + 1.5 * iqr)).sum()))\n"
    ),
    "Binary F1 Score Computation": (
        "import sys\n\n"
        "lines = sys.stdin.read().strip().splitlines()\n"
        "y_true = list(map(int, lines[0].split()))\n"
        "y_pred = list(map(int, lines[1].split()))\n"
        "tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)\n"
        "fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)\n"
        "fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)\n"
        "denom = 2 * tp + fp + fn\n"
        "print(f'{(2 * tp / denom) if denom else 0.0:.2f}')\n"
    ),
    "Top Earners by Department (SQL)": (
        "SELECT department, ROUND(AVG(salary), 2) AS avg_salary\n"
        "FROM employees\nGROUP BY department\nHAVING AVG(salary) >= 60000\nORDER BY avg_salary DESC;\n"
    ),
    "Customer Total Spend (SQL)": (
        "SELECT c.name, SUM(o.amount) AS total_spend\n"
        "FROM customers c\nJOIN orders o ON c.id = o.customer_id\n"
        "GROUP BY c.id, c.name\nORDER BY total_spend DESC, c.name ASC;\n"
    ),
    "Model Experiment Accuracy Summary (SQL)": (
        "SELECT model_name, MAX(accuracy) AS max_accuracy\n"
        "FROM experiments\nGROUP BY model_name\nORDER BY max_accuracy DESC;\n"
    ),
}

TRACK_DEFAULT_SKILL: dict[str, dict[str, str]] = {
    "python": {
        "core_syntax": "Python",
        "data_structures": "Data Structures",
        "control_flow_functions": "OOP and Functions",
        "oop_basics": "OOP and Functions",
        "error_handling_files": "Python",
        "stdlib_tools": "Python",
        "algorithms_complexity": "Algorithms",
    },
    "data_analyst": {
        "sql": "SQL",
        "pandas_analysis": "Pandas and Data Cleaning",
        "statistics_analyst": "Statistics and Metrics",
        "data_cleaning": "Pandas and Data Cleaning",
        "excel_spreadsheets": "Aggregation and Joins",
        "visualization_reporting": "Data Visualization",
        "business_thinking": "Statistics and Metrics",
    },
    "ai_data_science": {
        "python_data_science": "Python",
        "statistics_probability": "Statistics",
        "ml_fundamentals": "Machine Learning Fundamentals",
        "model_evaluation": "Machine Learning Fundamentals",
        "ai_dl_nlp_basics": "NLP and AI Concepts",
        "data_prep_ml": "Data Handling",
    },
}


def _retag_existing_banks(mcq_items: list[dict], coding_items: list[dict]) -> None:
    """Fix off-track coding placements, normalize MCQ topics, and add reference solutions."""
    for item in mcq_items:
        track = item["track"]
        item["topic"] = normalize_topic(track, item.get("topic", ""))
        item.setdefault("review_status", "approved")
        if track == "ai_data_science":
            txt = (item.get("question_text", "") + " " + item.get("explanation", "")).lower()
            if any(k in txt for k in ("confusion matrix", "precision", "recall", "f1", "roc", "auc", "rmse", "mse", "r-squared")):
                item["topic"] = "model_evaluation"
            elif any(k in txt for k in ("one-hot", "scaling", "standardscaler", "imput", "missing value", "outlier")):
                item["topic"] = "data_prep_ml"

    for prob in coding_items:
        prob.setdefault("review_status", "approved")
        title = prob.get("title", "")
        if title in REFERENCE_SOLUTIONS and not prob.get("reference_solution"):
            prob["reference_solution"] = REFERENCE_SOLUTIONS[title]
        # Move off-track SQL problems into data_analyst
        if title == "Top Earners by Department (SQL)" and prob.get("track") == "python":
            prob["track"] = "data_analyst"
            prob["category"] = "data_analysis"
            prob["primary_skill"] = "SQL"
            prob["secondary_skill"] = "Aggregation and Joins"
            logger.info("Moved '%s' from python -> data_analyst.", title)
        elif title == "Model Experiment Accuracy Summary (SQL)" and prob.get("track") == "ai_data_science":
            prob["track"] = "data_analyst"
            prob["category"] = "data_analysis"
            prob["primary_skill"] = "SQL"
            prob["secondary_skill"] = "Statistics and Metrics"
            logger.info("Moved '%s' from ai_data_science -> data_analyst.", title)


SUBTOPIC_ANGLES: dict[str, dict[str, list[str]]] = {
    "python": {
        "core_syntax": ["integer division vs float division", "mutable vs immutable types", "type conversion int/str/float", "truthy and falsy values", "variable aliasing vs copying"],
        "data_structures": ["list slicing with negative step", "dict.get() vs bracket access", "set operations union/intersection", "tuple unpacking", "list vs dict comprehension"],
        "control_flow_functions": ["mutable default argument pitfall", "*args and **kwargs unpacking", "LEGB variable scope", "lambda with sorted() key", "recursion base case"],
        "oop_basics": ["__init__ and self parameter", "inheritance and super()", "class attribute vs instance attribute", "__str__ vs __repr__", "encapsulation with _single and __double underscore", "isinstance vs type"],
        "error_handling_files": ["try/except/else/finally execution order", "raising ValueError on invalid input", "with open() context manager closing", "catching specific vs broad exceptions"],
        "stdlib_tools": ["virtual environment isolation", "pip freeze and requirements.txt", "git status vs git commit", "import module vs from module import"],
        "algorithms_complexity": ["binary search O(log n) requirement", "dict lookup O(1) vs list scan O(n)", "time complexity of nested loops", "two-pointer technique on sorted list"],
    },
    "data_analyst": {
        "sql": ["INNER JOIN vs LEFT JOIN with unmatched rows", "WHERE vs HAVING filtering", "COUNT(*) vs COUNT(column) with NULL", "GROUP BY with SUM and AVG", "ORDER BY with LIMIT for top-N", "RANK() vs DENSE_RANK() window function", "IS NULL vs = NULL", "DISTINCT vs GROUP BY"],
        "pandas_analysis": ["loc label indexing vs iloc integer indexing", "groupby().agg() multiple metrics", "merge() how='left' vs 'inner'", "value_counts(dropna=False)", "pivot_table() vs groupby()", "boolean indexing with & and |"],
        "statistics_analyst": ["mean vs median with skewed outliers", "standard deviation interpretation", "IQR and 25th/75th percentiles", "correlation vs causation", "sampling bias", "empirical 68-95-99.7 rule"],
        "data_cleaning": ["detecting and dropping duplicate rows", "fillna() vs dropna() impact", "converting string dates with pd.to_datetime", "standardizing inconsistent text casing/whitespace"],
        "excel_spreadsheets": ["VLOOKUP/XLOOKUP exact match vs approximate", "Excel Pivot Table rows/values", "COUNTIFS vs SUMIFS formula"],
        "visualization_reporting": ["bar chart vs line chart for time series", "histogram vs scatter plot", "truncated y-axis misleading chart", "choosing a KPI for retention or conversion"],
        "business_thinking": ["interpreting A/B test conversion lift", "choosing median over mean for revenue per user", "cohort retention metric meaning"],
    },
    "ai_data_science": {
        "python_data_science": ["numpy array broadcasting rules", "vectorized numpy operations vs Python loops", "train_test_split random_state reproducibility", "numpy shape vs reshape(-1, 1)"],
        "statistics_probability": ["conditional probability P(A|B)", "independent events multiplication rule", "p-value interpretation in hypothesis testing", "normal distribution z-score", "bias vs variance of an estimator"],
        "ml_fundamentals": ["overfitting vs underfitting diagnosis", "data leakage during preprocessing", "k-fold cross-validation purpose", "L1 vs L2 regularization effect", "class imbalance impact on accuracy", "k-means clustering vs k-NN classification", "decision tree overfitting and max_depth"],
        "model_evaluation": ["precision vs recall trade-off in medical/fraud detection", "F1-score harmonic mean", "confusion matrix false positives vs false negatives", "ROC-AUC threshold independence", "RMSE vs MAE sensitivity to outliers", "R-squared interpretation"],
        "ai_dl_nlp_basics": ["ReLU activation function purpose", "gradient descent learning rate too high/low", "epoch vs batch size", "TF-IDF weighting rare vs common words", "cosine similarity for text embeddings", "LLM hallucination meaning"],
        "data_prep_ml": ["fitting StandardScaler only on train set", "one-hot encoding vs label encoding for nominal categories", "handling missing values before model training"],
    },
}


def _generate_mcq_batch_via_ollama(
    db,
    client: OllamaClient,
    dedup: EmbeddingDeduplicator,
    track: str,
    topic: str,
    skill: str,
    angles: list[str],
    existing_samples: list[str],
    count: int,
) -> list[dict]:
    """Generate a batch of intern-level MCQs for (track, topic), guard-check, and deduplicate."""
    avoid_block = "\n".join(f"- {q}" for q in existing_samples[-8:])
    angles_str = ", ".join(angles[:max(3, count)])
    prompt = (
        f"Generate {count} DISTINCT original intern-level MCQs for track='{track}', topic='{topic}', primary_skill='{skill}'.\n"
        f"Cover these distinct angles: {angles_str}.\n"
        "Rules:\n"
        "- Difficulty: easy or medium only (difficulty_level 1, 2, or 3).\n"
        "- Exactly 4 distinct options, 1 clearly correct answer (correct_index 0..3).\n"
        "- NEVER use 'All of the above', 'None of the above', or 'Both A and B'.\n"
        "- Stay strictly inside the track scope: NO pandas/numpy/SQL/ML in python; NO ML training/OOP in data_analyst; NO Flask/Django/pure OOP trivia in ai_data_science.\n"
        f"- Do NOT repeat any of these existing questions:\n{avoid_block}\n"
        'Return strict JSON only: {"questions": [{"topic": "...", "difficulty": "easy|medium", "difficulty_level": 2, '
        '"primary_skill": "...", "question_text": "...", "options": ["...", "...", "...", "..."], '
        '"correct_index": 0, "explanation": "..."}]}'
    )
    accepted: list[dict] = []
    try:
        raw_obj = client.generate_json(prompt=prompt)
        raw_list = raw_obj.get("questions") or []
    except Exception as exc:
        logger.debug("Batch MCQ JSON failed (%s/%s): %s", track, topic, exc)
        return accepted

    for raw in raw_list:
        if len(accepted) >= count:
            break
        try:
            raw["topic"] = topic
            raw["primary_skill"] = skill
            raw.setdefault("difficulty", "medium")
            raw.setdefault("difficulty_level", 2)
            validated = GeneratedMCQ.model_validate(raw)
        except Exception:
            continue

        det = check_mcq_rules_and_keywords(
            db,
            track=track,
            topic=topic,
            primary_skill=skill,
            question_text=validated.question_text,
            options=validated.options,
            correct_index=validated.correct_index,
            difficulty_level=validated.difficulty_level,
            explanation=validated.explanation,
            source_type="bank",
        )
        if not det.passed:
            logger.info("Track Guard rejected (%s/%s): %s", track, topic, det.reasons)
            continue

        if dedup.is_duplicate_and_add(validated.question_text, check_global=True):
            logger.info("Duplicate generated MCQ rejected (%s/%s).", track, topic)
            continue

        llm_guard = verify_track_with_llm(
            intended_track=track,
            question_text=validated.question_text,
            options=validated.options,
            llm_client=client,
        )
        if not llm_guard.passed:
            logger.info("LLM Track Guard rejected (%s/%s): %s", track, topic, llm_guard.reasons)
            continue

        accepted.append({
            "track": track,
            "topic": topic,
            "difficulty": validated.difficulty,
            "question_text": validated.question_text,
            "options": validated.options,
            "correct_index": validated.correct_index,
            "explanation": validated.explanation,
            "primary_skill": skill,
            "secondary_skill": None,
            "difficulty_level": validated.difficulty_level,
            "review_status": "pending",
        })
    return accepted


def _generate_coding_via_ollama(
    db,
    client: OllamaClient,
    track: str,
    existing_titles: set[str],
    slot_idx: int,
) -> dict | None:
    """Generate one intern-level coding problem for track and verify with Track Guard."""
    if track == "python":
        p_type, cat, skill = "python", "coding", ["Python", "Data Structures", "Algorithms", "OOP and Functions"][slot_idx % 4]
        guidance = "Core Python stdlib only (strings, dicts, lists, simple OOP class, or basic algorithm). NO pandas/numpy/SQL."
    elif track == "data_analyst":
        if slot_idx % 3 == 0:
            p_type, cat, skill = "sql", "data_analysis", "SQL"
            guidance = "In-memory SQLite SQL task on a realistic business table. starter_code MUST ONLY be '-- Write your SQL query below\\nSELECT \\n' (NEVER include the answer)."
        else:
            p_type, cat, skill = "python", "data_analysis", ["Pandas and Data Cleaning", "Aggregation and Joins", "Statistics and Metrics"][slot_idx % 3]
            guidance = "Pandas/numpy CSV-via-stdin task (cleaning, groupby, filtering, IQR/percentile). Read CSV from sys.stdin."
    else:
        if slot_idx % 2 == 0:
            p_type, cat, skill = "python", "data_analysis", ["Data Handling", "Statistics", "Python"][slot_idx % 3]
            guidance = "Numpy/pandas feature engineering, normalization, outlier detection, or summary metric reading from sys.stdin."
        else:
            p_type, cat, skill = "python", "ml_ai", ["Machine Learning Fundamentals", "NLP and AI Concepts"][slot_idx % 2]
            guidance = "Tiny deterministic ML/NLP calculation from sys.stdin (precision/recall, accuracy, cosine similarity, word frequency, or 1-NN)."

    prompt = (
        f"Generate ONE original intern-level coding problem for track='{track}', problem_type='{p_type}', category='{cat}', primary_skill='{skill}'.\n"
        f"Guidance: {guidance}\n"
        "Requirements:\n"
        "- Unique concise title not in: " + ", ".join(sorted(existing_titles)[:10]) + "\n"
        "- 2 sample_cases and 5 hidden_cases, each {'input': '...', 'output': '...'}\n"
        "- starter_code must NOT contain the solution.\n"
        "- reference_solution must be complete, valid, and match the expected outputs.\n"
        'Return strict JSON only: {"title": "...", "concept_tag": "...", "difficulty": "easy|medium", "difficulty_level": 2, '
        '"statement": "...", "input_format": "...", "output_format": "...", "constraints": "...", '
        '"starter_code": "...", "reference_solution": "...", '
        '"sample_cases": [{"input": "...", "output": "..."}, {"input": "...", "output": "..."}], '
        '"hidden_cases": [{"input": "...", "output": "..."}, {"input": "...", "output": "..."}, {"input": "...", "output": "..."}, {"input": "...", "output": "..."}, {"input": "...", "output": "..."}]}'
    )
    for attempt in range(2):
        try:
            raw = client.generate_json(prompt=prompt)
            title = str(raw.get("title", "")).strip()
            if not title or title.lower() in {t.lower() for t in existing_titles}:
                continue
            sample_cases = raw.get("sample_cases") or []
            hidden_cases = raw.get("hidden_cases") or []
            if len(sample_cases) < 2 or not (5 <= len(hidden_cases) <= 8):
                continue
            starter = str(raw.get("starter_code", ""))
            ref_sol = str(raw.get("reference_solution", ""))
            if p_type == "sql":
                starter = "-- Write your SQL query below\nSELECT \n"
            concept_tag = re.sub(r"[^a-z0-9_]+", "_", str(raw.get("concept_tag", f"{track}_{slot_idx}")).lower()).strip("_") or f"{track}_{slot_idx}"
            diff_lvl = max(1, min(4, int(raw.get("difficulty_level", 2))))
            guard = check_coding_rules_and_keywords(
                db,
                track=track,
                problem_type=p_type,
                category=cat,
                concept_tag=concept_tag,
                primary_skill=skill,
                title=title,
                statement=str(raw.get("statement", "")),
                starter_code=starter,
                reference_solution=ref_sol,
                difficulty_level=diff_lvl,
                hidden_cases_count=len(hidden_cases),
            )
            if not guard.passed:
                logger.info("Track Guard rejected generated coding (%s): %s", track, guard.reasons)
                continue
            return {
                "track": track,
                "category": cat,
                "problem_type": p_type,
                "concept_tag": concept_tag,
                "difficulty": "easy" if diff_lvl <= 2 else "medium",
                "primary_skill": skill,
                "secondary_skill": None,
                "difficulty_level": diff_lvl,
                "title": title,
                "statement": str(raw.get("statement", "")),
                "input_format": str(raw.get("input_format", "")),
                "output_format": str(raw.get("output_format", "")),
                "constraints": str(raw.get("constraints", "")),
                "starter_code": starter,
                "reference_solution": ref_sol,
                "sample_cases": sample_cases[:2],
                "hidden_cases": hidden_cases[:8],
                "time_limit_seconds": 5,
                "memory_limit_mb": 256,
                "review_status": "pending",
            }
        except Exception as exc:
            logger.debug("Coding generation attempt %d failed (%s): %s", attempt + 1, track, exc)
    return None


def main() -> None:
    init_db()
    db = SessionLocal()
    seed_skill_taxonomy(db)
    seed_track_scopes(db)

    mcq_path = ROOT / "data" / "seed_mcq.json"
    coding_path = ROOT / "data" / "seed_coding.json"
    mcq_items: list[dict] = json.loads(mcq_path.read_text(encoding="utf-8"))
    coding_items: list[dict] = json.loads(coding_path.read_text(encoding="utf-8"))

    _retag_existing_banks(mcq_items, coding_items)

    client = OllamaClient(timeout=120.0)
    dedup = EmbeddingDeduplicator(client=client)
    from app.services.question_selector import normalized_text_hash
    for existing in mcq_items:
        dedup._session_hashes.add(normalized_text_hash(existing["question_text"]))
        dedup._session_texts.append(existing["question_text"])

    # 1. Fill MCQs to 60 per track according to topic shares
    for track in ("python", "data_analyst", "ai_data_science"):
        scope = get_track_scope_dict(db, track) or {}
        shares: dict[str, float] = scope.get("topic_shares", {})
        current_for_track = [m for m in mcq_items if m["track"] == track]
        topic_counts = Counter(m["topic"] for m in current_for_track)
        needed_total = max(0, 60 - len(current_for_track))
        logger.info("Track %s: %d MCQs existing, need %d more to reach 60.", track, len(current_for_track), needed_total)

        # Build prioritized topic queue based on deficit vs 60 * target_share
        max_loops = 20
        loops = 0
        while sum(1 for m in mcq_items if m["track"] == track) < 60 and loops < max_loops:
            loops += 1
            remaining_for_track = 60 - sum(1 for m in mcq_items if m["track"] == track)
            deficits = {
                t: round(60 * share) - topic_counts.get(t, 0)
                for t, share in shares.items()
            }
            target_topic = max(deficits, key=lambda k: deficits[k])
            want = min(max(1, deficits[target_topic], 4), remaining_for_track, 5)
            skill = TRACK_DEFAULT_SKILL[track].get(target_topic, "Python")
            angles = SUBTOPIC_ANGLES.get(track, {}).get(target_topic, [target_topic])
            existing_samples = [m["question_text"] for m in mcq_items if m["track"] == track and m["topic"] == target_topic]
            batch = _generate_mcq_batch_via_ollama(db, client, dedup, track, target_topic, skill, angles, existing_samples, want)
            for generated in batch:
                mcq_items.append(generated)
                topic_counts[target_topic] += 1
            logger.info("Added %d pending MCQ(s) [%s/%s] (%d/60).", len(batch), track, target_topic, sum(1 for m in mcq_items if m["track"] == track))
        mcq_path.write_text(json.dumps(mcq_items, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. Fill Coding problems to 15 per track
    existing_titles = {p["title"] for p in coding_items}
    for track in ("python", "data_analyst", "ai_data_science"):
        idx = 0
        attempts = 0
        while sum(1 for p in coding_items if p["track"] == track) < 15 and attempts < 25:
            attempts += 1
            prob = _generate_coding_via_ollama(db, client, track, existing_titles, idx)
            idx += 1
            if not prob:
                logger.warning("Skipping coding slot %d for %s after retries.", idx, track)
                continue
            coding_items.append(prob)
            existing_titles.add(prob["title"])
            logger.info("Added pending coding problem [%s] '%s' (%d/15).", track, prob["title"], sum(1 for p in coding_items if p["track"] == track))
        coding_path.write_text(json.dumps(coding_items, indent=2, ensure_ascii=False), encoding="utf-8")

    mcq_path.write_text(json.dumps(mcq_items, indent=2, ensure_ascii=False), encoding="utf-8")
    coding_path.write_text(json.dumps(coding_items, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Saved %d MCQs and %d coding problems to seed JSON files.", len(mcq_items), len(coding_items))

    # Sync seed banks cleanly into portal.db (preserving any candidate rows untouched)
    db.query(MCQQuestion).filter(MCQQuestion.source_type == "bank").delete()
    db.query(CodingProblem).delete()
    db.commit()
    mcq_inserted = seed_mcq_bank(db, seed_path=mcq_path)
    coding_inserted = seed_coding_bank(db, seed_path=coding_path)
    logger.info("Synced DB: %d bank MCQs, %d coding problems.", mcq_inserted, coding_inserted)
    db.close()


if __name__ == "__main__":
    main()
