"""Safe, read-only in-memory SQLite execution engine for the shared SQL coding slot."""

from __future__ import annotations

import math
import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any

_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(PRAGMA|ATTACH|DETACH|INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|VACUUM|REINDEX|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|ANALYZE)\b",
    re.IGNORECASE,
)

# SQLite authorizer action codes (stable C constants)
_SQLITE_OK = 0
_SQLITE_DENY = 1
_SQLITE_SELECT = 21
_SQLITE_READ = 20
_SQLITE_FUNCTION = 31
_SQLITE_RECURSIVE = 33
_ALLOWED_AUTH_ACTIONS = {_SQLITE_SELECT, _SQLITE_READ, _SQLITE_FUNCTION, _SQLITE_RECURSIVE}


@dataclass
class SQLRunResult:
    ok: bool
    rows: list[tuple[Any, ...]] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    error: str = ""
    timed_out: bool = False
    truncated: bool = False
    runtime_ms: float = 0.0


def _strip_sql_comments_and_strings(sql: str) -> str:
    """Strip single-quoted literals and SQL comments for safe statement validation."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] != "\n":
                i += 1
            out.append(" ")
        elif ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
        elif ch == "'":
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append(" '' ")
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def validate_sql_query(sql: str) -> tuple[bool, str]:
    """Allow strictly one SELECT or WITH statement; reject DDL, DML, PRAGMA, ATTACH, and multi-statements."""
    raw = (sql or "").strip()
    if not raw:
        return False, "Query is empty."
    stripped = _strip_sql_comments_and_strings(raw).strip()
    if not stripped:
        return False, "Query contains only comments."
    # Allow a single optional trailing semicolon, forbid any internal semicolon
    without_trailing = stripped[:-1].strip() if stripped.endswith(";") else stripped
    if ";" in without_trailing:
        return False, "Multiple SQL statements are not allowed."
    first_word = without_trailing.split(None, 1)[0].upper() if without_trailing.split() else ""
    if first_word not in ("SELECT", "WITH"):
        return False, "Only a single SELECT or WITH query is allowed."
    m = _FORBIDDEN_KEYWORDS.search(without_trailing)
    if m:
        return False, f"Forbidden SQL keyword '{m.group(1).upper()}' is not allowed."
    return True, ""


def execute_readonly_sqlite(
    query: str,
    setup_sql: str,
    *,
    timeout_seconds: float = 3.0,
    max_rows: int = 1000,
) -> SQLRunResult:
    """Execute `query` inside a fresh, read-only in-memory SQLite database with progress timeout."""
    ok, err = validate_sql_query(query)
    if not ok:
        return SQLRunResult(ok=False, error=err)

    t0 = time.perf_counter()
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(setup_sql)

        def _authorizer(action: int, *_args: Any) -> int:
            return _SQLITE_OK if action in _ALLOWED_AUTH_ACTIONS else _SQLITE_DENY

        deadline = time.perf_counter() + float(timeout_seconds)

        def _progress() -> int:
            return 1 if time.perf_counter() > deadline else 0

        conn.set_authorizer(_authorizer)
        conn.set_progress_handler(_progress, 10000)

        cur = conn.cursor()
        clean_q = query.strip().rstrip(";")
        cur.execute(clean_q)
        cols = [d[0] for d in (cur.description or [])]
        fetched = cur.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows = [tuple(r) for r in fetched[:max_rows]]
        return SQLRunResult(
            ok=True,
            rows=rows,
            columns=cols,
            truncated=truncated,
            runtime_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    except sqlite3.OperationalError as exc:
        msg = str(exc)
        if "interrupted" in msg.lower():
            return SQLRunResult(
                ok=False,
                timed_out=True,
                error=f"Query exceeded {timeout_seconds:.1f}s time limit.",
                runtime_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        return SQLRunResult(
            ok=False,
            error=msg,
            runtime_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    except sqlite3.DatabaseError as exc:
        return SQLRunResult(
            ok=False,
            error=str(exc),
            runtime_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    finally:
        conn.close()


def _cell_equal(a: Any, b: Any, tol: float = 1e-4) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if math.isnan(float(a)) and math.isnan(float(b)):
            return True
        return abs(float(a) - float(b)) <= tol
    return str(a).strip() == str(b).strip()


def _canonical_sort_key(row: tuple[Any, ...], tol: float = 1e-4) -> tuple[Any, ...]:
    key_parts: list[tuple[int, str]] = []
    for v in row:
        if v is None:
            key_parts.append((0, ""))
        elif isinstance(v, (int, float)):
            # Quantize to 3 decimals so near-equal floats sort consistently
            key_parts.append((1, f"{round(float(v), 3):020.3f}"))
        else:
            key_parts.append((2, str(v).strip()))
    return tuple(key_parts)


def compare_result_sets(
    actual_rows: list[tuple[Any, ...]],
    expected_rows: list[tuple[Any, ...]],
    *,
    order_sensitive: bool = False,
    numeric_tolerance: float = 1e-4,
) -> bool:
    """Compare SQL result sets by column position, NULL-aware, with numeric tolerance."""
    if len(actual_rows) != len(expected_rows):
        return False
    if not actual_rows:
        return True
    if any(len(a) != len(e) for a, e in zip(actual_rows, expected_rows)):
        # Check column width consistently even when unordered
        if not order_sensitive and sorted(len(r) for r in actual_rows) != sorted(len(r) for r in expected_rows):
            return False
        if order_sensitive:
            return False

    a_list = list(actual_rows)
    e_list = list(expected_rows)
    if not order_sensitive:
        a_list.sort(key=lambda r: _canonical_sort_key(r, numeric_tolerance))
        e_list.sort(key=lambda r: _canonical_sort_key(r, numeric_tolerance))

    for a_row, e_row in zip(a_list, e_list):
        if len(a_row) != len(e_row):
            return False
        if not all(_cell_equal(ac, ec, numeric_tolerance) for ac, ec in zip(a_row, e_row)):
            return False
    return True


def evaluate_sql_against_datasets(
    candidate_sql: str,
    reference_sql: str,
    datasets: list[dict[str, Any]],
    *,
    order_sensitive: bool = False,
    timeout_seconds: float = 3.0,
) -> list[dict[str, Any]]:
    """Run candidate_sql and reference_sql on every dataset and return per-dataset results."""
    results: list[dict[str, Any]] = []
    for ds in datasets:
        name = str(ds.get("name", "dataset"))
        visibility = str(ds.get("visibility", "hidden"))
        setup_sql = str(ds.get("setup_sql", ""))
        ref_res = execute_readonly_sqlite(reference_sql, setup_sql, timeout_seconds=timeout_seconds)
        cand_res = execute_readonly_sqlite(candidate_sql, setup_sql, timeout_seconds=timeout_seconds)
        passed = False
        if ref_res.ok and cand_res.ok:
            passed = compare_result_sets(
                cand_res.rows,
                ref_res.rows,
                order_sensitive=order_sensitive,
            )
        results.append(
            {
                "name": name,
                "visibility": visibility,
                "passed": passed,
                "status": "pass" if passed else ("timeout" if cand_res.timed_out else "fail"),
                "error": cand_res.error,
                "expected_row_count": len(ref_res.rows),
                "actual_row_count": len(cand_res.rows),
                "runtime_ms": cand_res.runtime_ms,
                "expected_preview": [list(r) for r in ref_res.rows[:5]] if visibility == "sample" else [],
                "actual_preview": [list(r) for r in cand_res.rows[:5]] if visibility == "sample" else [],
            }
        )
    return results
