"""Bank audit CLI script: checks duplicates, pool sizes per track/topic/skill/level, and warnings."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.database import SessionLocal  # noqa: E402
from app.services.question_quality import audit_question_banks  # noqa: E402


def main() -> int:
    db = SessionLocal()
    try:
        report = audit_question_banks(db)
    finally:
        db.close()

    print("=== QUESTION BANK AUDIT ===")
    print(f"MCQ exact duplicate groups : {len(report['mcq_exact_duplicates'])}")
    for d in report["mcq_exact_duplicates"]:
        print(f"  [EXACT MCQ] track={d['track']} ids={d['ids']} text={d['sample']!r}")
    print(f"MCQ near duplicate pairs   : {len(report['mcq_near_duplicates'])}")
    for d in report["mcq_near_duplicates"][:10]:
        print(f"  [NEAR MCQ] track={d['track']} ids=({d['id1']}, {d['id2']}) sim={d['similarity']}")
    print(f"Coding exact duplicates    : {len(report['coding_exact_duplicates'])}")
    for d in report["coding_exact_duplicates"]:
        print(f"  [EXACT CODING] track={d['track']} ids={d['ids']} title={d['title']!r}")

    for tr, info in report["track_summary"].items():
        print(
            f"\nTrack: {tr} | Blueprint: {info['mcq_count']} MCQs ({info['mcq_minutes']}m), "
            f"{info['coding_count']} Coding ({info['coding_minutes']}m)"
        )
        print(f"  Pool totals: {info['mcq_pool_total']} MCQs, {info['coding_pool_total']} Coding problems")
        print(f"  Topics: {json.dumps(info['by_topic'])}")
        for warn in info["warnings"]:
            print(f"  [WARN] {warn}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
