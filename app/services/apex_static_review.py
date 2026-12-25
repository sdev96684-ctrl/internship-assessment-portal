"""Deterministic static-review analyzer for Salesforce Apex track_code submissions.

Apex is NOT executed in the sandbox. Submissions receive deterministic structural
checks and are ALWAYS marked provisional=True, needs_hr_review=True until HR reviews.
"""

from __future__ import annotations

import re
from typing import Any

_SOQL_RE = re.compile(r"\[\s*SELECT\b", re.IGNORECASE)
_DML_RE = re.compile(r"\b(?:insert|update|delete|upsert|Database\.(?:insert|update|delete|upsert))\b", re.IGNORECASE)
_LOOP_RE = re.compile(r"\b(?:for|while)\s*\(", re.IGNORECASE)
_COLLECTION_RE = re.compile(r"\b(?:Set|Map|List)\s*<", re.IGNORECASE)
_NULL_CHECK_RE = re.compile(r"(?:!=\s*null|==\s*null|String\.isBlank|String\.isNotBlank|String\.isEmpty|String\.isNotEmpty)", re.IGNORECASE)
_ADD_ERROR_RE = re.compile(r"\.addError\s*\(", re.IGNORECASE)
_HANDLER_RE = re.compile(r"\bclass\s+\w*(?:Handler|Service|Helper|Resource|Batch|Queueable)\b|\b\w+Handler\.\w+\s*\(", re.IGNORECASE)

DEFAULT_APEX_RUBRIC: list[dict[str, Any]] = [
    {"key": "bulkified_collections", "label": "Bulkified collections (Set/Map/List)", "weight": 20},
    {"key": "no_soql_in_loop", "label": "No SOQL queries inside loops", "weight": 25},
    {"key": "no_dml_in_loop", "label": "No DML statements inside loops", "weight": 25},
    {"key": "null_safety", "label": "Null / blank checks present", "weight": 15},
    {"key": "separation_of_concerns", "label": "Handler / service separation", "weight": 15},
]


def _strip_comments_and_strings(code: str) -> str:
    """Remove // comments, /* */ comments, and single-quoted strings so checks don't hit literals."""
    out: list[str] = []
    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        if ch == "/" and i + 1 < n and code[i + 1] == "/":
            while i < n and code[i] != "\n":
                i += 1
            out.append(" ")
        elif ch == "/" and i + 1 < n and code[i + 1] == "*":
            i += 2
            while i + 1 < n and not (code[i] == "*" and code[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
        elif ch == "'":
            i += 1
            while i < n:
                if code[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if code[i] == "'":
                    i += 1
                    break
                i += 1
            out.append(" '' ")
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _extract_loop_bodies(cleaned: str) -> list[str]:
    """Extract brace-delimited bodies of for/while loops (best-effort brace matching)."""
    bodies: list[str] = []
    for m in _LOOP_RE.finditer(cleaned):
        brace_idx = cleaned.find("{", m.end())
        semi_idx = cleaned.find(";", m.end())
        if brace_idx == -1 or (semi_idx != -1 and semi_idx < brace_idx):
            continue
        depth = 0
        for pos in range(brace_idx, len(cleaned)):
            if cleaned[pos] == "{":
                depth += 1
            elif cleaned[pos] == "}":
                depth -= 1
                if depth == 0:
                    bodies.append(cleaned[brace_idx : pos + 1])
                    break
    return bodies


def analyze_apex_static(
    code: str,
    rubric: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run deterministic structural checks on Apex code against `rubric`."""
    raw = (code or "").strip()
    active_rubric = rubric if rubric else DEFAULT_APEX_RUBRIC
    if not raw:
        return {
            "mode": "static_review",
            "provisional": True,
            "needs_hr_review": True,
            "score_percent": 0.0,
            "summary": "Empty submission (0/100). Awaiting HR review.",
            "checks": [
                {
                    "key": item["key"],
                    "label": item["label"],
                    "weight": float(item["weight"]),
                    "passed": False,
                    "evidence": "No code submitted.",
                }
                for item in active_rubric
            ],
        }

    cleaned = _strip_comments_and_strings(raw)
    loop_bodies = _extract_loop_bodies(cleaned)

    soql_in_loop = any(_SOQL_RE.search(body) for body in loop_bodies)
    dml_in_loop = any(_DML_RE.search(body) for body in loop_bodies)
    has_collection = bool(_COLLECTION_RE.search(cleaned))
    has_null_check = bool(_NULL_CHECK_RE.search(cleaned))
    has_add_error = bool(_ADD_ERROR_RE.search(cleaned))
    has_handler = bool(_HANDLER_RE.search(cleaned))

    evaluators: dict[str, tuple[bool, str]] = {
        "bulkified_collections": (
            has_collection,
            "Uses Set/Map/List collections for bulk processing." if has_collection else "No Set/Map/List bulk collections detected.",
        ),
        "no_soql_in_loop": (
            not soql_in_loop,
            "No SOQL query detected inside loop body." if not soql_in_loop else "SOQL query detected inside a loop body.",
        ),
        "no_dml_in_loop": (
            not dml_in_loop,
            "No DML statement detected inside loop body." if not dml_in_loop else "DML statement detected inside a loop body.",
        ),
        "null_safety": (
            has_null_check,
            "Null/blank checks found." if has_null_check else "No explicit null/blank guard detected.",
        ),
        "uses_add_error": (
            has_add_error,
            "Uses addError() to surface record-level errors." if has_add_error else "No addError() call detected.",
        ),
        "separation_of_concerns": (
            has_handler,
            "Uses a Handler/Service/Helper class structure." if has_handler else "Consider delegating logic to a Handler or Service class.",
        ),
    }

    checks: list[dict[str, Any]] = []
    total_weight = 0.0
    earned_weight = 0.0
    for item in active_rubric:
        key = str(item["key"])
        weight = float(item.get("weight", 1.0))
        total_weight += weight
        passed, evidence = evaluators.get(key, (False, "Requires manual HR evaluation."))
        if passed:
            earned_weight += weight
        checks.append(
            {
                "key": key,
                "label": str(item.get("label", key)),
                "weight": weight,
                "passed": passed,
                "evidence": evidence,
            }
        )

    score_pct = round((100.0 * earned_weight / total_weight), 2) if total_weight > 0 else 0.0
    passed_count = sum(1 for c in checks if c["passed"])
    return {
        "mode": "static_review",
        "provisional": True,
        "needs_hr_review": True,
        "score_percent": score_pct,
        "summary": f"Static review (provisional): {passed_count}/{len(checks)} structural checks passed ({score_pct}%). Mandatory HR review required.",
        "checks": checks,
    }
