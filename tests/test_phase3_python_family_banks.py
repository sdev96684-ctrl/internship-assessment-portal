"""Phase 3 tests: verify all 36 from-scratch Python-family track_code problems."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_BANKS = {
    "python": _ROOT / "data" / "seed_track_code_python.json",
    "data_analyst": _ROOT / "data" / "seed_track_code_data_analyst.json",
    "ai_data_science": _ROOT / "data" / "seed_track_code_ai_data_science.json",
}
_PUZZLE_WORDS = ("palindrome", "fizzbuzz", "factorial", "two_sum", "fibonacci", "reverse_string", "prime")


def _run(code: str, stdin_data: str) -> str:
    proc = subprocess.run(
        [sys.executable, "-c", code],
        input=stdin_data,
        text=True,
        capture_output=True,
        timeout=5,
    )
    return proc.stdout.strip() if proc.returncode == 0 else "__ERROR__"


def test_all_36_python_family_track_code_problems_valid_and_passing() -> None:
    seen_concepts: set[str] = set()
    for track, path in _BANKS.items():
        assert path.exists(), f"Missing bank: {path}"
        probs = json.loads(path.read_text(encoding="utf-8"))
        assert len(probs) >= 12, f"Expected >= 12 for {track}, got {len(probs)}"
        for p in probs:
            assert p["track"] == track
            assert p["slot"] == "track_code"
            assert p["language"] == "python"
            assert p["starter_code"] == ""
            assert int(p["difficulty_level"]) in (4, 5)
            assert 15 <= int(p["estimated_minutes"]) <= 18
            assert len(p["sample_cases"]) == 2
            assert 6 <= len(p["hidden_cases"]) <= 10
            ct = str(p["concept_tag"]).lower()
            assert not any(pw in ct for pw in _PUZZLE_WORDS), f"Puzzle concept rejected: {ct}"
            assert ct not in seen_concepts, f"Duplicate concept_tag: {ct}"
            seen_concepts.add(ct)

            all_cases = p["sample_cases"] + p["hidden_cases"]
            for c in all_cases:
                actual = _run(p["reference_solution"], c["input"])
                assert actual == c["output"].strip(), f"Ref mismatch on {p['title']}: {actual!r} != {c['output']!r}"
            # Empty submission must fail at least all hidden cases
            empty_pass = sum(1 for c in p["hidden_cases"] if _run("", c["input"]) == c["output"].strip())
            assert empty_pass == 0, f"Empty code passed on {p['title']}"
