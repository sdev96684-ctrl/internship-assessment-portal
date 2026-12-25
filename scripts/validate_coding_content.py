"""Quality-gate validator for all new 2-slot coding banks (SQL shared + all 5 track_code banks)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_PUZZLE_WORDS = ("palindrome", "fizzbuzz", "factorial", "two_sum", "fibonacci", "reverse_string", "prime")

_BANKS: list[tuple[str, str, str, int]] = [
    ("data/seed_sql_slot.json", "sql", "sqlite_sql", 14),
    ("data/seed_track_code_python.json", "track_code", "python", 12),
    ("data/seed_track_code_data_analyst.json", "track_code", "python", 12),
    ("data/seed_track_code_ai_data_science.json", "track_code", "python", 12),
    ("data/dotnet/coding.json", "track_code", "csharp", 12),
    ("data/salesforce/apex_coding.json", "track_code", "apex", 10),
]


def validate_all_banks() -> list[str]:
    errors: list[str] = []
    seen_concepts: set[str] = set()
    for rel, expected_slot, expected_lang, min_count in _BANKS:
        path = _ROOT / rel
        if not path.exists():
            errors.append(f"Missing bank file: {rel}")
            continue
        items = json.loads(path.read_text(encoding="utf-8"))
        if len(items) < min_count:
            errors.append(f"{rel}: has {len(items)} problems, requires >= {min_count}")
        for idx, p in enumerate(items, start=1):
            label = f"{rel}[{idx}] ({p.get('title', 'untitled')})"
            if p.get("slot") != expected_slot:
                errors.append(f"{label}: slot={p.get('slot')!r} != {expected_slot!r}")
            if p.get("language") != expected_lang:
                errors.append(f"{label}: language={p.get('language')!r} != {expected_lang!r}")
            if p.get("starter_code", None) != "":
                errors.append(f"{label}: starter_code must be empty string (from scratch)")
            if int(p.get("difficulty_level", 0)) not in (4, 5):
                errors.append(f"{label}: difficulty_level={p.get('difficulty_level')} not in (4, 5)")
            est = int(p.get("estimated_minutes", 0))
            if est <= 0:
                errors.append(f"{label}: missing/invalid estimated_minutes={est}")
            ct = str(p.get("concept_tag", "")).lower().strip()
            if not ct:
                errors.append(f"{label}: missing concept_tag")
            elif any(pw in ct for pw in _PUZZLE_WORDS):
                errors.append(f"{label}: puzzle-style concept_tag forbidden: {ct}")
            elif ct in seen_concepts:
                errors.append(f"{label}: duplicate concept_tag across banks: {ct}")
            seen_concepts.add(ct)
            stmt_low = str(p.get("statement", "")).lower()
            if expected_lang == "sqlite_sql" and "sqlite" not in stmt_low:
                errors.append(f"{label}: SQL statement must state SQLite dialect")
            if expected_lang == "apex" and "not executed" not in stmt_low:
                errors.append(f"{label}: Apex statement must state it is not executed")
    return errors


def main() -> int:
    errors = validate_all_banks()
    if errors:
        print(f"FAILED: {len(errors)} validation error(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"PASS: All {len(_BANKS)} coding banks passed quality gates (0 errors).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
