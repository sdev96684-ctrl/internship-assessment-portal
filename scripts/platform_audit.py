"""Platform structural audit scanner (P1-P6) with AST, DB, settings, and hygiene checks."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.execution import SUPPORTED_PROBLEM_TYPES as _EXEC_SUPPORTED_PROBLEM_TYPES

TRACK_KEYS = {"python", "data_analyst", "ai_data_science"}
SECTION_KEYS = {"aptitude", "theory", "technical_mcq", "coding"}
SUPPORTED_PROBLEM_TYPES = set(_EXEC_SUPPORTED_PROBLEM_TYPES.keys())


@dataclass
class Finding:
    check: str
    location: str
    detail: str


def _load_allowlist(path: Path) -> dict[str, set[str]]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: set(v) for k, v in raw.items() if isinstance(v, list)}


def _is_allowlisted(allowlist: dict[str, set[str]], check: str, location: str) -> bool:
    entries = allowlist.get(check, set())
    return location in entries or any(location.startswith(e) for e in entries)


def _iter_py_files(dirs: list[Path]) -> list[Path]:
    out: list[Path] = []
    for d in dirs:
        if not d.exists():
            continue
        for p in sorted(d.rglob("*.py")):
            if "__pycache__" in p.parts:
                continue
            out.append(p)
    return out


def _check_track_literals(allowlist: dict[str, set[str]]) -> list[Finding]:
    """(a) AST scan for track key literals, Literal[...], or track tuples outside app/tracks.py."""
    findings: list[Finding] = []
    for path in _iter_py_files([BASE_DIR / "app", BASE_DIR / "scripts"]):
        rel = path.relative_to(BASE_DIR).as_posix()
        if rel == "app/tracks.py" or rel == "scripts/platform_audit.py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError as exc:
            findings.append(Finding("track_literals", f"{rel}:1", f"SyntaxError: {exc}"))
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in TRACK_KEYS:
                loc = f"{rel}:{node.lineno}"
                if not _is_allowlisted(allowlist, "track_literals", loc):
                    findings.append(Finding("track_literals", loc, f"Hard-coded track literal '{node.value}'"))
            elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == "Literal":
                elts = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
                vals = {e.value for e in elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
                if vals & TRACK_KEYS:
                    loc = f"{rel}:{node.lineno}"
                    if not _is_allowlisted(allowlist, "track_literals", loc):
                        findings.append(Finding("track_literals", loc, f"Literal[...] with track keys {sorted(vals)}"))
    return findings


def _check_section_literals(allowlist: dict[str, set[str]]) -> list[Finding]:
    """(b) AST scan for section key literals outside app/sections.py."""
    findings: list[Finding] = []
    for path in _iter_py_files([BASE_DIR / "app"]):
        rel = path.relative_to(BASE_DIR).as_posix()
        if rel == "app/sections.py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in SECTION_KEYS:
                loc = f"{rel}:{node.lineno}"
                if not _is_allowlisted(allowlist, "section_literals", loc):
                    findings.append(Finding("section_literals", loc, f"Hard-coded section literal '{node.value}'"))
    return findings


def _check_seed_loaders(allowlist: dict[str, set[str]]) -> list[Finding]:
    """(c) Detect seed_* functions that return early when table count > 0."""
    findings: list[Finding] = []
    for path in _iter_py_files([BASE_DIR / "app" / "services"]):
        rel = path.relative_to(BASE_DIR).as_posix()
        src = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("seed_"):
                func_src = ast.get_source_segment(src, node) or ""
                if re.search(r"\.count\(\)\s*\n?\s*if\s+existing\s*>\s*0\s*:\s*\n?\s*return\s+0", func_src):
                    loc = f"{rel}:{node.lineno}"
                    if not _is_allowlisted(allowlist, "seed_loaders", loc):
                        findings.append(Finding("seed_loaders", loc, f"{node.name}() returns early when table is non-empty"))
    return findings


def _check_settings_drift(db_path: Path, allowlist: dict[str, set[str]]) -> tuple[list[Finding], list[dict[str, Any]]]:
    """(d) Compare stored app_settings against SETTING_SPECS and check per-track/section completeness."""
    from app.config import get_settings
    from app.services.runtime_settings import SETTING_SPECS

    findings: list[Finding] = []
    summary_rows: list[dict[str, Any]] = []
    settings_obj = get_settings()

    stored: dict[str, str] = {}
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        try:
            cur = conn.cursor()
            if cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='app_settings'").fetchone():
                for k, v_json in cur.execute("SELECT key, value_json FROM app_settings").fetchall():
                    stored[k] = v_json
        finally:
            conn.close()

    env_keys = set(os.environ.keys())
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                env_keys.add(line.split("=", 1)[0].strip().upper())

    for spec in SETTING_SPECS:
        in_db = spec.key in stored
        in_env = spec.key.upper() in env_keys
        source = "database" if in_db else ("env" if in_env else "code_default")
        if in_db:
            try:
                eff_val = json.loads(stored[spec.key])
            except Exception:
                eff_val = stored[spec.key]
        elif hasattr(settings_obj, spec.key):
            eff_val = getattr(settings_obj, spec.key)
        else:
            eff_val = spec.default

        default_parsed = spec.default
        if spec.value_type == "json" and isinstance(spec.default, str):
            try:
                default_parsed = json.loads(spec.default)
            except Exception:
                pass
        if isinstance(eff_val, str) and spec.value_type == "json":
            try:
                eff_val = json.loads(eff_val)
            except Exception:
                pass

        differs = eff_val != default_parsed
        summary_rows.append(
            {
                "key": spec.key,
                "source": source,
                "in_db": in_db,
                "differs_from_default": differs,
            }
        )

        if not in_db:
            loc = f"app_settings:{spec.key}"
            if not _is_allowlisted(allowlist, "settings_drift", loc):
                findings.append(Finding("settings_drift", loc, "Missing key in stored app_settings"))
        elif differs:
            loc = f"app_settings:{spec.key}:diff"
            if not _is_allowlisted(allowlist, "settings_drift", loc):
                findings.append(Finding("settings_drift", loc, f"Stored value differs from code default (source={source})"))

        # Check per-track / per-section completeness for known JSON settings
        if spec.key in ("aptitude_track_mix", "exam_sections_config") and isinstance(eff_val, dict):
            for t in sorted(TRACK_KEYS):
                if t not in eff_val:
                    loc = f"app_settings:{spec.key}:{t}"
                    if not _is_allowlisted(allowlist, "settings_drift", loc):
                        findings.append(Finding("settings_drift", loc, f"Missing track '{t}' in {spec.key}"))
        if spec.key == "section_weights" and isinstance(eff_val, dict):
            for s in sorted(SECTION_KEYS):
                if s not in eff_val:
                    loc = f"app_settings:{spec.key}:{s}"
                    if not _is_allowlisted(allowlist, "settings_drift", loc):
                        findings.append(Finding("settings_drift", loc, f"Missing section '{s}' in section_weights"))

    return findings, summary_rows


def _check_capabilities(db_path: Path, allowlist: dict[str, set[str]]) -> list[Finding]:
    """(e) Verify all coding problems and seed items use sandbox-supported problem_type."""
    findings: list[Finding] = []
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        try:
            cur = conn.cursor()
            if cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='coding_problems'").fetchone():
                for pid, track, ptype in cur.execute("SELECT id, track, problem_type FROM coding_problems").fetchall():
                    if ptype not in SUPPORTED_PROBLEM_TYPES:
                        loc = f"coding_problems:{pid}"
                        if not _is_allowlisted(allowlist, "capabilities", loc):
                            findings.append(Finding("capabilities", loc, f"Unsupported problem_type='{ptype}' for track={track}"))
        finally:
            conn.close()
    # Also check app/services/coding_service.py for any explicit runner declaration
    cs_path = BASE_DIR / "app" / "services" / "coding_service.py"
    if cs_path.exists() and not (BASE_DIR / "app" / "execution.py").exists():
        loc = "app/execution.py"
        if not _is_allowlisted(allowlist, "capabilities", loc):
            findings.append(Finding("capabilities", loc, "No central app/execution.py capability registry declaring supported problem_types"))
    return findings


def _check_data_hygiene(db_path: Path, allowlist: dict[str, set[str]]) -> list[Finding]:
    """(f) Check synthetic candidates in real DB and test/script references to portal.db."""
    findings: list[Finding] = []
    if db_path.exists():
        conn = sqlite3.connect(str(db_path))
        try:
            cur = conn.cursor()
            if cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='candidates'").fetchone():
                synth_cnt = cur.execute(
                    "SELECT COUNT(*) FROM candidates WHERE email LIKE '%@t.com' OR email LIKE '%@example.com' OR full_name LIKE 'S\\_%' ESCAPE '\\'"
                ).fetchone()[0]
                if synth_cnt > 0:
                    loc = f"{db_path.name}:candidates"
                    if not _is_allowlisted(allowlist, "data_hygiene", loc):
                        findings.append(Finding("data_hygiene", loc, f"{synth_cnt} synthetic candidate rows present in {db_path.name}"))
        finally:
            conn.close()

    for path in _iter_py_files([BASE_DIR / "tests", BASE_DIR / "scripts"]):
        rel = path.relative_to(BASE_DIR).as_posix()
        if rel == "scripts/platform_audit.py":
            continue
        text = path.read_text(encoding="utf-8")
        if "SessionLocal" in text and "portal.db" not in text and "DATABASE_URL" not in text and rel.startswith("scripts/"):
            loc = rel
            if not _is_allowlisted(allowlist, "data_hygiene", loc):
                findings.append(Finding("data_hygiene", loc, "Script uses SessionLocal without isolated --db / DATABASE_URL guard"))
    return findings


def _check_insecure_defaults(allowlist: dict[str, set[str]]) -> list[Finding]:
    """(g) Check non-dev startup secrets guard and .gitignore / .dockerignore coverage."""
    findings: list[Finding] = []
    main_text = (BASE_DIR / "app" / "main.py").read_text(encoding="utf-8")
    if "validate_startup_secrets" not in main_text:
        loc = "app/main.py:validate_startup_secrets"
        if not _is_allowlisted(allowlist, "insecure_defaults", loc):
            findings.append(Finding("insecure_defaults", loc, "Missing non-dev startup guard for default SECRET_KEY / ADMIN_PASSWORD"))

    required_ignores = [".env", "portal.db", "uploads", "chroma_db"]
    for ignore_name in (".gitignore", ".dockerignore"):
        p = BASE_DIR / ignore_name
        if not p.exists():
            findings.append(Finding("insecure_defaults", ignore_name, f"{ignore_name} is missing"))
            continue
        content = p.read_text(encoding="utf-8")
        for pat in required_ignores:
            if pat not in content:
                loc = f"{ignore_name}:{pat}"
                if not _is_allowlisted(allowlist, "insecure_defaults", loc):
                    findings.append(Finding("insecure_defaults", loc, f"{ignore_name} does not ignore '{pat}'"))
    return findings


def _check_skill_tags(db_path: Path, allowlist: dict[str, set[str]]) -> list[Finding]:
    """(h) Check case-insensitive duplicate skill names and unknown skill tags not in track taxonomy."""
    findings: list[Finding] = []
    if not db_path.exists():
        return findings
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "skill_taxonomy" not in tables:
            return findings
        tax_by_track: dict[str, set[str]] = {}
        seen_ci: dict[str, dict[str, str]] = {}
        for r in conn.execute("SELECT track, skill_name FROM skill_taxonomy WHERE is_active = 1").fetchall():
            tr = r["track"]
            sk = r["skill_name"]
            tax_by_track.setdefault(tr, set()).add(sk)
            low = " ".join(sk.split()).lower()
            prev = seen_ci.setdefault(tr, {}).get(low)
            if prev and prev != sk:
                loc = f"skill_taxonomy:{tr}:{sk}"
                if not _is_allowlisted(allowlist, "skill_tags", loc):
                    findings.append(Finding("skill_tags", loc, f"Case-insensitive duplicate skill '{prev}' vs '{sk}'"))
            seen_ci[tr][low] = sk

        if "skill_reports" in tables:
            for r in conn.execute("SELECT candidate_id, skill_scores_json FROM skill_reports").fetchall():
                try:
                    items = json.loads(r["skill_scores_json"] or "[]")
                except Exception:
                    continue
                names = [str(it.get("skill_name", "")).strip().lower() for it in items if str(it.get("skill_name", "")).strip()]
                if len(names) != len(set(names)):
                    loc = f"skill_reports:candidate_{r['candidate_id']}"
                    if not _is_allowlisted(allowlist, "skill_tags", loc):
                        findings.append(Finding("skill_tags", loc, "Case-insensitive duplicate skill_name in SkillReport"))

        for tbl, cols, extra_where in (
            ("mcq_questions", ("primary_skill", "secondary_skill"), "AND section_type = 'technical_mcq'"),
            ("theory_questions", ("skill",), ""),
            ("coding_problems", ("primary_skill", "secondary_skill"), ""),
        ):
            if tbl not in tables:
                continue
            col_sql = ", ".join(cols)
            for r in conn.execute(f"SELECT id, track, {col_sql} FROM {tbl} WHERE is_active = 1 {extra_where}").fetchall():
                valid = tax_by_track.get(r["track"], set())
                if not valid:
                    continue
                for col in cols:
                    val = (r[col] or "").strip()
                    if val and val not in valid:
                        loc = f"{tbl}:{r['track']}:{col}:{val}"
                        if not _is_allowlisted(allowlist, "skill_tags", loc):
                            findings.append(Finding("skill_tags", loc, f"{tbl} id={r['id']} has skill '{val}' not in {r['track']} taxonomy"))
    finally:
        conn.close()
    return findings


def _check_admin_ui_contracts(allowlist: dict[str, set[str]]) -> list[Finding]:
    """Verify no colour literals in admin.css, every nav entry has a route, and labels are non-empty."""
    findings: list[Finding] = []
    admin_css = BASE_DIR / "app" / "static" / "css" / "admin.css"
    if admin_css.exists():
        css_text = admin_css.read_text(encoding="utf-8")
        for idx, line in enumerate(css_text.splitlines(), start=1):
            if re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", line):
                loc = f"admin.css:{idx}"
                if not _is_allowlisted(allowlist, "admin_ui", loc):
                    findings.append(Finding("admin_ui", loc, "Color literal outside tokens.css in admin.css"))

    try:
        from app.admin_nav import ADMIN_NAV_ITEMS
        from app.labels import ADMIN_STATUS_LABELS, EXAM_STATUS_LABELS
        from app.routers.admin import router as admin_router

        registered_paths = {getattr(r, "path", "") for r in admin_router.routes}
        for item in ADMIN_NAV_ITEMS:
            if item.feature_flag:
                continue
            if item.url not in registered_paths:
                loc = f"nav:{item.key}"
                if not _is_allowlisted(allowlist, "admin_ui", loc):
                    findings.append(Finding("admin_ui", loc, f"Nav entry '{item.key}' URL {item.url} not registered"))
        for k, v in {**ADMIN_STATUS_LABELS, **EXAM_STATUS_LABELS}.items():
            if not str(v).strip():
                findings.append(Finding("admin_ui", f"label:{k}", "Empty label in app/labels.py"))
    except Exception as exc:
        findings.append(Finding("admin_ui", "import", f"Failed to inspect admin UI contracts: {exc}"))
    return findings


def _check_topic_quotas(allowlist: dict[str, set[str]]) -> list[Finding]:
    """Verify every registered track can satisfy all allowed MCQ counts under mcq_max_per_topic."""
    findings: list[Finding] = []
    try:
        from app.tracks import list_tracks, validate_track_topic_quotas

        for spec in list_tracks():
            errs = validate_track_topic_quotas(spec)
            if errs and not _is_allowlisted(allowlist, "topic_quotas", spec.key):
                for err in errs:
                    findings.append(Finding("topic_quotas", spec.key, err))
    except Exception as exc:
        findings.append(Finding("topic_quotas", "import", f"Failed to validate topic quotas: {exc}"))
    return findings


def _check_salesforce_content(allowlist: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    if _is_allowlisted(allowlist, "salesforce_content", "all"):
        return findings
    try:
        from scripts.validate_salesforce_content import validate_all

        for err in validate_all(use_docker=False, random_oracle_count=0):
            findings.append(Finding("salesforce_content", "data/salesforce", err))
    except Exception as exc:
        findings.append(Finding("salesforce_content", "import", f"Failed to validate Salesforce content: {exc}"))
    return findings


def _check_tracked_secrets(allowlist: dict[str, set[str]]) -> list[Finding]:
    """Fail if .env, portal.db*, or debug.log are tracked in git."""
    import subprocess

    findings: list[Finding] = []
    allowed = allowlist.get("tracked_secrets", set())
    try:
        res = subprocess.run(
            ["git", "ls-files"],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode != 0:
            return findings
        for line in res.stdout.splitlines():
            path = line.strip()
            name = Path(path).name
            if name in (".env", "debug.log") or name.startswith("portal.db"):
                if path not in allowed:
                    findings.append(Finding("tracked_secrets", path, f"Sensitive or runtime file '{path}' is tracked by git"))
    except Exception:
        return findings
    return findings


def run_audit(db_path: Path, allowlist_path: Path) -> tuple[list[Finding], list[dict[str, Any]]]:
    allowlist = _load_allowlist(allowlist_path)
    findings: list[Finding] = []
    findings.extend(_check_track_literals(allowlist))
    findings.extend(_check_section_literals(allowlist))
    findings.extend(_check_seed_loaders(allowlist))
    drift_findings, settings_summary = _check_settings_drift(db_path, allowlist)
    findings.extend(drift_findings)
    findings.extend(_check_capabilities(db_path, allowlist))
    findings.extend(_check_data_hygiene(db_path, allowlist))
    findings.extend(_check_insecure_defaults(allowlist))
    findings.extend(_check_skill_tags(db_path, allowlist))
    findings.extend(_check_admin_ui_contracts(allowlist))
    findings.extend(_check_topic_quotas(allowlist))
    findings.extend(_check_salesforce_content(allowlist))
    findings.extend(_check_tracked_secrets(allowlist))
    return findings, settings_summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Platform structural audit scanner (P1-P6)")
    parser.add_argument("--db", default=str(BASE_DIR / "portal.db"), help="Path to SQLite database to audit")
    parser.add_argument("--allowlist", default=str(BASE_DIR / "data" / "platform_audit_allowlist.json"))
    parser.add_argument("--markdown", default="", help="Optional path to write markdown report")
    args = parser.parse_args()

    findings, settings_summary = run_audit(Path(args.db), Path(args.allowlist))

    by_check: dict[str, int] = {}
    for f in findings:
        by_check[f.check] = by_check.get(f.check, 0) + 1

    print("=== PLATFORM AUDIT SUMMARY ===")
    for k in ("track_literals", "section_literals", "seed_loaders", "settings_drift", "capabilities", "data_hygiene", "insecure_defaults", "skill_tags", "admin_ui", "topic_quotas", "salesforce_content", "tracked_secrets"):
        print(f"  {k:20s}: {by_check.get(k, 0)}")
    print(f"  TOTAL FINDINGS      : {len(findings)}")

    if args.markdown:
        out = Path(args.markdown)
        out.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Platform Audit Baseline",
            "",
            f"Total findings: **{len(findings)}**",
            "",
            "| Check | Findings |",
            "| --- | ---: |",
        ]
        for k in ("track_literals", "section_literals", "seed_loaders", "settings_drift", "capabilities", "data_hygiene", "insecure_defaults", "skill_tags", "admin_ui", "topic_quotas", "salesforce_content", "tracked_secrets"):
            lines.append(f"| `{k}` | {by_check.get(k, 0)} |")
        lines.extend(["", "## Detailed Findings", "", "| Check | Location | Detail |", "| --- | --- | --- |"])
        for f in findings:
            detail_clean = f.detail.replace("|", "/")
            lines.append(f"| `{f.check}` | `{f.location}` | {detail_clean} |")
        lines.extend(["", "## Settings Precedence Snapshot", "", "| Key | Source | In DB | Differs From Code Default |", "| --- | --- | --- | --- |"])
        for row in settings_summary:
            lines.append(f"| `{row['key']}` | `{row['source']}` | {row['in_db']} | {row['differs_from_default']} |")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Saved markdown report to {out}")

    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
