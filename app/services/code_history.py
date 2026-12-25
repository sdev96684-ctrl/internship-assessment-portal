"""Code-change history normalization, meaningful diffing, flag detection, and admin summary."""

from __future__ import annotations

import ast
import base64
from collections import Counter
from datetime import datetime, timezone
import difflib
import hashlib
import io
import re
import tokenize
import zlib
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.candidate import Candidate
from app.models.coding import CandidateCodingProblem, CodeSnapshot, CodingProblem, CodingRunLog


def compress_code(code: str, max_bytes: int = 50000) -> str:
    """Truncate to max_bytes if needed, zlib-compress, and base64-encode UTF-8 source."""
    raw = (code or "").encode("utf-8")[:max_bytes]
    return base64.b64encode(zlib.compress(raw, level=6)).decode("ascii")


def decompress_code(encoded: str) -> str:
    """Decode base64 + zlib-compressed code snapshot back to UTF-8 text."""
    if not encoded:
        return ""
    try:
        return zlib.decompress(base64.b64decode(encoded.encode("ascii"))).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _python_tokens_fallback(code: str) -> list[str]:
    """Tokenize Python ignoring comments and formatting whitespace."""
    tokens: list[str] = []
    try:
        reader = io.StringIO(code).readline
        for tok in tokenize.generate_tokens(reader):
            if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER):
                continue
            if tok.string.strip():
                tokens.append(tok.string)
    except Exception:
        cleaned = re.sub(r"#.*", "", code)
        tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|==|!=|<=|>=|->|\S", cleaned)
    return tokens


def normalize_code_tokens(code: str, problem_type: str = "python") -> tuple[str, list[str], int]:
    """
    Normalize code for meaningful diffing:
    - Python: AST dump (ignores comments & formatting) + token list + statement count; falls back to tokenizer on SyntaxError.
    - SQL: strips comments, lowercases, and splits normalized SQL tokens.
    Returns (normalized_hash, tokens, statement_count).
    """
    src = code or ""
    if problem_type == "sql":
        no_block = re.sub(r"/\*.*?\*/", " ", src, flags=re.DOTALL)
        no_line = re.sub(r"--[^\n]*", " ", no_block)
        tokens = re.findall(r"[a-z0-9_]+|[(),.*;=<>!+-]+", no_line.lower())
        norm_str = " ".join(tokens)
        stmt_count = max(1, sum(1 for t in tokens if t in ("select", "from", "where", "group", "having", "order", "join", "limit", ";"))) if tokens else 0
        norm_hash = hashlib.sha256(norm_str.encode("utf-8")).hexdigest()
        return norm_hash, tokens, stmt_count

    tokens = _python_tokens_fallback(src)
    try:
        tree = ast.parse(src)
        # Strip standalone string docstrings so comment/docstring-only edits have same AST hash
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and getattr(node, "body", None):
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    node.body = node.body[1:]
        ast_repr = ast.dump(tree, include_attributes=False)
        stmt_count = sum(1 for n in ast.walk(tree) if isinstance(n, ast.stmt))
        norm_hash = hashlib.sha256(ast_repr.encode("utf-8")).hexdigest()
        return norm_hash, tokens, stmt_count
    except SyntaxError:
        norm_str = " ".join(tokens)
        stmt_count = max(1, len([ln for ln in src.splitlines() if ln.strip() and not ln.strip().startswith("#")])) if tokens else 0
        norm_hash = hashlib.sha256(norm_str.encode("utf-8")).hexdigest()
        return norm_hash, tokens, stmt_count


def _token_diff_counts(prev_tokens: list[str], cur_tokens: list[str]) -> tuple[int, int]:
    """Compute multiset token additions and removals between two token lists."""
    c_prev = Counter(prev_tokens)
    c_cur = Counter(cur_tokens)
    added = sum((c_cur - c_prev).values())
    removed = sum((c_prev - c_cur).values())
    return added, removed


def _enforce_snapshot_cap(db: Session, assignment_id: int, max_snapshots: int) -> None:
    """Keep first, last, and all flagged snapshots when thinning above max_snapshots."""
    rows = (
        db.query(CodeSnapshot)
        .filter(CodeSnapshot.assignment_id == assignment_id)
        .order_by(CodeSnapshot.sequence_no.asc())
        .all()
    )
    if len(rows) <= max_snapshots:
        return

    keep_ids = {rows[0].id, rows[-1].id}
    for r in rows:
        if r.flag_large_insert or r.flag_whole_solution_appeared or r.flag_no_intermediate_steps:
            keep_ids.add(r.id)

    deletable = [r for r in rows if r.id not in keep_ids]
    excess = len(rows) - max_snapshots
    for r in deletable[:excess]:
        db.delete(r)


def record_code_snapshot(
    db: Session,
    candidate: Candidate,
    assignment: CandidateCodingProblem,
    problem: CodingProblem,
    code: str,
    trigger: str,
    seconds_since_open: int = 0,
    sample_result_summary: str | None = None,
    is_large_insert: bool = False,
) -> CodeSnapshot | None:
    """
    Evaluate whether `code` represents a meaningful change and store a compressed snapshot.
    Whitespace-only and comment-only edits are never stored.
    """
    from app.services.runtime_settings import get_all_runtime_settings

    settings = get_settings()
    rt = get_all_runtime_settings(db)
    max_bytes = int(rt.get("code_snapshot_max_code_bytes", settings.code_snapshot_max_code_bytes))
    min_single_tokens = int(rt.get("code_history_min_tokens_single_step", 25))
    min_change_ratio = float(rt.get("code_snapshot_min_change_ratio", settings.code_snapshot_min_change_ratio))

    truncated = (code or "")[:max_bytes]
    norm_hash, cur_tokens, cur_stmts = normalize_code_tokens(truncated, problem_type=problem.problem_type)

    last = (
        db.query(CodeSnapshot)
        .filter(CodeSnapshot.assignment_id == assignment.id)
        .order_by(CodeSnapshot.sequence_no.desc())
        .first()
    )

    if last is not None and last.normalized_hash == norm_hash:
        # Whitespace-only or comment-only edit: never store.
        # Still update flags if trigger is submit/time_end and history is sparse.
        if trigger in ("submit", "time_end"):
            starter_hash, _, _ = normalize_code_tokens(problem.starter_code or "", problem_type=problem.problem_type)
            is_unchanged = not (truncated or "").strip() or norm_hash == starter_hash
            total_cnt = db.query(CodeSnapshot).filter(CodeSnapshot.assignment_id == assignment.id).count()
            if is_unchanged:
                last.flag_starter_unchanged = True
                last.flag_no_intermediate_steps = False
                db.commit()
            elif total_cnt <= 2 and last.token_count >= min_single_tokens:
                last.flag_no_intermediate_steps = True
                db.commit()
        return None

    if last is None:
        _, starter_tokens, starter_stmts = normalize_code_tokens(problem.starter_code or "", problem_type=problem.problem_type)
        tokens_added, tokens_removed = _token_diff_counts(starter_tokens, cur_tokens)
        stmts_added = max(0, cur_stmts - starter_stmts)
        stmts_removed = max(0, starter_stmts - cur_stmts)
        prev_token_count = len(starter_tokens)
        seconds_since_prev = max(0, int(seconds_since_open or 0))
        seq_no = 1
    else:
        prev_code = decompress_code(last.code_compressed)
        _, prev_tokens, prev_stmts = normalize_code_tokens(prev_code, problem_type=problem.problem_type)
        tokens_added, tokens_removed = _token_diff_counts(prev_tokens, cur_tokens)
        stmts_added = max(0, cur_stmts - prev_stmts)
        stmts_removed = max(0, prev_stmts - cur_stmts)
        prev_token_count = len(prev_tokens)
        now_utc = datetime.now(timezone.utc)
        last_utc = last.created_at if last.created_at.tzinfo else last.created_at.replace(tzinfo=timezone.utc)
        seconds_since_prev = max(0, int((now_utc - last_utc).total_seconds()))
        seq_no = last.sequence_no + 1

    change_ratio = (tokens_added + tokens_removed) / max(1, prev_token_count)
    stmt_changed = (stmts_added + stmts_removed) >= 1

    if last is not None and trigger not in ("run", "submit", "large_insert", "time_end"):
        if change_ratio < min_change_ratio and not stmt_changed:
            return None

    starter_hash, _, _ = normalize_code_tokens(problem.starter_code or "", problem_type=problem.problem_type)
    is_unchanged = not (truncated or "").strip() or norm_hash == starter_hash

    flag_large = bool(not is_unchanged and (is_large_insert or trigger == "large_insert"))
    flag_whole = bool(
        not is_unchanged
        and tokens_added >= 20
        and len(cur_tokens) > 0
        and (tokens_added / len(cur_tokens)) >= 0.65
        and (last is None or prev_token_count <= 15)
    )
    existing_count = db.query(CodeSnapshot).filter(CodeSnapshot.assignment_id == assignment.id).count()
    flag_no_steps = bool(
        not is_unchanged
        and trigger in ("submit", "time_end")
        and existing_count <= 1
        and len(cur_tokens) >= min_single_tokens
    )

    snap = CodeSnapshot(
        candidate_id=candidate.id,
        assignment_id=assignment.id,
        problem_id=problem.id,
        sequence_no=seq_no,
        trigger=trigger,
        code_compressed=compress_code(truncated, max_bytes=max_bytes),
        normalized_hash=norm_hash,
        token_count=len(cur_tokens),
        tokens_added=tokens_added,
        tokens_removed=tokens_removed,
        statements_added=stmts_added,
        statements_removed=stmts_removed,
        seconds_since_open=max(0, int(seconds_since_open or 0)),
        seconds_since_prev=seconds_since_prev,
        sample_result_summary=(sample_result_summary or "")[:250] or None,
        flag_large_insert=flag_large,
        flag_whole_solution_appeared=flag_whole,
        flag_no_intermediate_steps=flag_no_steps,
        flag_starter_unchanged=is_unchanged,
    )
    db.add(snap)
    db.flush()
    _enforce_snapshot_cap(db, assignment.id, settings.code_snapshot_max_per_problem)
    db.commit()
    db.refresh(snap)
    return snap


def compute_version_diff(code_a: str, code_b: str) -> str:
    """Return a clean unified diff between two snapshot strings."""
    lines_a = (code_a or "").splitlines()
    lines_b = (code_b or "").splitlines()
    diff = list(difflib.unified_diff(lines_a, lines_b, fromfile="Earlier", tofile="Later", lineterm=""))
    return "\n".join(diff) if diff else "(No textual differences)"


def get_assignment_code_history(db: Session, assignment_id: int) -> dict[str, Any]:
    """Return decoded snapshots and a deterministic code-computed evolution summary for HR."""
    rows = (
        db.query(CodeSnapshot)
        .filter(CodeSnapshot.assignment_id == assignment_id)
        .order_by(CodeSnapshot.sequence_no.asc())
        .all()
    )
    versions: list[dict[str, Any]] = []
    flagged_notes: list[str] = []

    for idx, r in enumerate(rows, start=1):
        flags: list[str] = []
        if r.flag_large_insert:
            flags.append("large_insert")
        if r.flag_whole_solution_appeared:
            flags.append("whole_solution_appeared")
        if r.flag_no_intermediate_steps:
            flags.append("no_intermediate_steps")
        if getattr(r, "flag_starter_unchanged", False):
            flags.append("starter_unchanged")
        if flags:
            flagged_notes.append(f"v{idx} ({', '.join(flags)})")

        cur_code = decompress_code(r.code_compressed)
        prev_code = versions[-1]["code"] if versions else ""
        diff_from_prev = compute_version_diff(prev_code, cur_code) if versions else ""
        delta_chars = (len(cur_code) - len(prev_code)) if versions else len(cur_code)
        versions.append(
            {
                "id": r.id,
                "version": idx,
                "sequence_no": r.sequence_no,
                "trigger": r.trigger,
                "timestamp": r.created_at.strftime("%Y-%m-%d %H:%M:%S UTC") if r.created_at else "-",
                "seconds_since_open": r.seconds_since_open,
                "seconds_since_prev": r.seconds_since_prev,
                "char_count": len(cur_code),
                "delta_chars": delta_chars,
                "token_count": r.token_count,
                "tokens_added": r.tokens_added,
                "tokens_removed": r.tokens_removed,
                "statements_added": r.statements_added,
                "statements_removed": r.statements_removed,
                "sample_result_summary": r.sample_result_summary,
                "flags": flags,
                "code": cur_code,
                "diff_from_prev": diff_from_prev,
            }
        )

    if not versions:
        summary = "No meaningful code revisions recorded."
    else:
        span_sec = max(v["seconds_since_open"] for v in versions)
        span_label = f"{span_sec // 60}m {span_sec % 60}s" if span_sec >= 60 else f"{span_sec}s"
        summary = f"{len(versions)} meaningful revision(s) over {span_label}."
        if flagged_notes:
            summary += " Flagged: " + "; ".join(flagged_notes) + "."

    return {
        "assignment_id": assignment_id,
        "count": len(versions),
        "summary": summary,
        "versions": versions,
    }


def record_coding_run_log(
    db: Session,
    candidate_id: int,
    assignment_id: int,
    problem_id: int,
    action_type: str,
    code: str,
    problem_type: str,
    passed_count: int,
    total_count: int,
    error_type: str | None,
    execution_time_ms: int,
) -> CodingRunLog:
    """Persist every Run or Submit click with code hash and changed_since_prev."""
    norm_hash, _, _ = normalize_code_tokens(code or "", problem_type=problem_type)
    prev = (
        db.query(CodingRunLog)
        .filter(CodingRunLog.assignment_id == assignment_id)
        .order_by(CodingRunLog.occurred_at.desc(), CodingRunLog.id.desc())
        .first()
    )
    changed = True if prev is None else (prev.code_hash != norm_hash)
    row = CodingRunLog(
        candidate_id=candidate_id,
        assignment_id=assignment_id,
        problem_id=problem_id,
        action_type=action_type,
        code_hash=norm_hash,
        changed_since_prev=changed,
        passed_count=passed_count,
        total_count=total_count,
        error_type=(error_type or "")[:60] or None,
        execution_time_ms=max(0, int(execution_time_ms)),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_assignment_run_summary(
    db: Session,
    assignment_id: int,
    coding_started_at: datetime | None = None,
) -> dict[str, Any]:
    """Compute HR run/submit metrics and result trend for one coding assignment."""
    rows = (
        db.query(CodingRunLog)
        .filter(CodingRunLog.assignment_id == assignment_id)
        .order_by(CodingRunLog.occurred_at.asc(), CodingRunLog.id.asc())
        .all()
    )
    runs = [r for r in rows if r.action_type == "run"]
    submits = [r for r in rows if r.action_type == "submit"]
    runs_changed = sum(1 for r in runs if r.changed_since_prev)
    runs_unchanged = len(runs) - runs_changed

    def _to_utc(dt: datetime) -> datetime:
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    time_to_first_run_sec: int | None = None
    if runs and coding_started_at:
        time_to_first_run_sec = max(
            0, int((_to_utc(runs[0].occurred_at) - _to_utc(coding_started_at)).total_seconds())
        )

    avg_between_runs_sec: float | None = None
    if len(runs) >= 2:
        gaps = [
            max(0.0, (_to_utc(runs[i].occurred_at) - _to_utc(runs[i - 1].occurred_at)).total_seconds())
            for i in range(1, len(runs))
        ]
        avg_between_runs_sec = round(sum(gaps) / len(gaps), 1)

    first_run_to_submit_sec: int | None = None
    if runs and submits:
        first_run_to_submit_sec = max(
            0, int((_to_utc(submits[-1].occurred_at) - _to_utc(runs[0].occurred_at)).total_seconds())
        )

    trend = [f"{r.passed_count}/{r.total_count}" for r in runs]

    return {
        "total_runs": len(runs),
        "runs_changed": runs_changed,
        "runs_unchanged": runs_unchanged,
        "total_submits": len(submits),
        "time_to_first_run_sec": time_to_first_run_sec,
        "avg_between_runs_sec": avg_between_runs_sec,
        "first_run_to_submit_sec": first_run_to_submit_sec,
        "result_trend": trend,
        "logs": [
            {
                "action_type": r.action_type,
                "occurred_at": r.occurred_at.strftime("%Y-%m-%d %H:%M:%S UTC") if r.occurred_at else "-",
                "changed_since_prev": r.changed_since_prev,
                "passed_count": r.passed_count,
                "total_count": r.total_count,
                "error_type": r.error_type or "-",
                "execution_time_ms": r.execution_time_ms,
            }
            for r in rows
        ],
    }


def get_candidate_run_totals(db: Session, candidate_id: int) -> dict[str, int]:
    """Compute candidate-level Run and Submit totals for HR."""
    rows = db.query(CodingRunLog).filter(CodingRunLog.candidate_id == candidate_id).all()
    runs = [r for r in rows if r.action_type == "run"]
    submits = [r for r in rows if r.action_type == "submit"]
    runs_changed = sum(1 for r in runs if r.changed_since_prev)
    return {
        "total_runs": len(runs),
        "runs_changed": runs_changed,
        "runs_unchanged": len(runs) - runs_changed,
        "total_submits": len(submits),
    }
