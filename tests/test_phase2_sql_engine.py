"""Phase 2 tests: read-only SQLite engine security, timeout, comparison, and 14-problem shared SQL bank."""

from __future__ import annotations

import json
from pathlib import Path

from app.services.sql_engine import (
    compare_result_sets,
    evaluate_sql_against_datasets,
    execute_readonly_sqlite,
    validate_sql_query,
)

_SQL_BANK_PATH = Path(__file__).resolve().parent.parent / "data" / "seed_sql_slot.json"
_PUZZLE_WORDS = ("palindrome", "fizzbuzz", "factorial", "two_sum", "fibonacci", "reverse_string", "prime")


def test_sql_validation_rejects_unsafe_and_multi_statement_queries() -> None:
    bad_queries = [
        "",
        "   -- just a comment",
        "PRAGMA table_info(users)",
        "ATTACH DATABASE ':memory:' AS extra",
        "DROP TABLE users",
        "INSERT INTO users VALUES (1)",
        "UPDATE users SET name='x'",
        "DELETE FROM users",
        "CREATE TABLE hack (x INT)",
        "SELECT 1; SELECT 2;",
        "SELECT /* comment */ 1; DROP TABLE users",
        "WITH c AS (SELECT 1) DELETE FROM users",
    ]
    for q in bad_queries:
        ok, err = validate_sql_query(q)
        assert not ok, f"Expected rejection for: {q!r}"
        assert err

    for good in (
        "SELECT 1;",
        "WITH cte AS (SELECT 1 AS a) SELECT a FROM cte",
        "SELECT 'DROP TABLE' AS literal_is_safe",
    ):
        ok, err = validate_sql_query(good)
        assert ok, f"Unexpected rejection for {good!r}: {err}"


def test_sql_timeout_aborts_runaway_recursive_cte() -> None:
    runaway = (
        "WITH RECURSIVE cnt(x) AS ("
        "  SELECT 1 UNION ALL SELECT x + 1 FROM cnt WHERE x < 100000000"
        ") SELECT COUNT(*) FROM cnt"
    )
    res = execute_readonly_sqlite(runaway, "", timeout_seconds=0.3)
    assert not res.ok
    assert res.timed_out


def test_sql_result_comparison_rules() -> None:
    # Order-insensitive + numeric tolerance + NULL-aware
    assert compare_result_sets([(2, 1.00001), (1, None)], [(1, None), (2, 1.0)], order_sensitive=False)
    # Order-sensitive fails when swapped
    assert not compare_result_sets([(2, 1.0), (1, None)], [(1, None), (2, 1.0)], order_sensitive=True)
    # Tolerance exceeded fails
    assert not compare_result_sets([(1, 1.05)], [(1, 1.0)], order_sensitive=False, numeric_tolerance=1e-4)
    # NULL vs empty string are NOT equal
    assert not compare_result_sets([(None,)], [("",)], order_sensitive=False)


def test_all_14_sql_slot_problems_pass_reference_and_reject_constants() -> None:
    assert _SQL_BANK_PATH.exists()
    problems = json.loads(_SQL_BANK_PATH.read_text(encoding="utf-8"))
    assert len(problems) >= 14

    seen_concepts: set[str] = set()
    for p in problems:
        assert p["slot"] == "sql"
        assert p["language"] == "sqlite_sql"
        assert p["starter_code"] == ""
        assert 10 <= int(p["estimated_minutes"]) <= 12
        assert int(p["difficulty_level"]) in (4, 5)
        assert "sqlite" in p["statement"].lower()
        assert "second highest salary" not in p["title"].lower()
        assert "second highest salary" not in p["statement"].lower()
        ct = str(p["concept_tag"]).lower()
        assert not any(pw in ct for pw in _PUZZLE_WORDS), f"Puzzle concept rejected: {ct}"
        assert ct not in seen_concepts, f"Duplicate SQL concept_tag: {ct}"
        seen_concepts.add(ct)

        datasets = p["datasets"]
        assert len(datasets) >= 2
        order_sens = bool(p.get("order_sensitive", False))

        # Reference passes all datasets
        ref_eval = evaluate_sql_against_datasets(
            p["reference_solution"], p["reference_solution"], datasets, order_sensitive=order_sens
        )
        assert all(r["passed"] for r in ref_eval), f"Reference failed for {p['title']}: {ref_eval}"

        # Empty query fails all datasets
        empty_eval = evaluate_sql_against_datasets("", p["reference_solution"], datasets, order_sensitive=order_sens)
        assert not any(r["passed"] for r in empty_eval), f"Empty passed for {p['title']}"

        # Constant SELECT 1 fails all datasets
        const_eval = evaluate_sql_against_datasets("SELECT 1", p["reference_solution"], datasets, order_sensitive=order_sens)
        assert not any(r["passed"] for r in const_eval), f"Constant SELECT 1 passed for {p['title']}"
