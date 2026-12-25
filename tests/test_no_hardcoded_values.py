"""Regression scan ensuring no disallowed hard-coded business literals exist in core JS or services."""

import ast
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent.parent

# Documented allowlist of benign structural numbers (e.g. 0, 1, 2, percentages 100, HTTP codes, string slicing)
ALLOWED_NUMBERS = {
    -1, 0, 0.0, 0.25, 0.5, 1, 1.0, 2, 2.0, 3, 4, 5, 10, 100, 100.0,
    200, 303, 400, 401, 403, 404, 409, 413, 429, 1000, 1024,
}


def test_proctoring_js_uses_portal_config() -> None:
    """proctoring.js must read thresholds and warning texts from window.PORTAL_CONFIG."""
    src = (ROOT / "app" / "static" / "js" / "proctoring.js").read_text(encoding="utf-8")
    assert "PORTAL_CONFIG" in src
    assert "cfg.focusGraceMs" in src
    assert "cfg.warningCooldownMs" in src
    assert "cfg.repeatThreshold" in src
    assert "cfg.warningText" in src
    assert "cfg.repeatWarningText" in src


def test_mcq_and_coding_templates_inject_portal_config() -> None:
    """Candidate exam templates must inject window.PORTAL_CONFIG from server runtime settings."""
    for name in ("mcq_exam.html", "coding_exam.html"):
        html = (ROOT / "app" / "templates" / name).read_text(encoding="utf-8")
        assert "window.PORTAL_CONFIG" in html


def test_no_hardcoded_12_in_mcq_exam_js_or_templates() -> None:
    """MCQ UI and templates must never hard-code 12 questions."""
    mcq_js = (ROOT / "app" / "static" / "js" / "mcq_exam.js").read_text(encoding="utf-8")
    mcq_html = (ROOT / "app" / "templates" / "mcq_exam.html").read_text(encoding="utf-8")
    assert not re.search(r"\bof 12\b", mcq_js)
    assert not re.search(r"\bof 12\b", mcq_html)


def test_integrity_service_has_no_unlisted_magic_thresholds() -> None:
    """app/services/integrity.py must read thresholds from runtime_settings, not unlisted magic numbers."""
    src = (ROOT / "app" / "services" / "integrity.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    # Ignore module-level SIGNAL_WEIGHTS defaults dict; check function bodies
    bad_literals: list[tuple[int, object]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, (int, float)):
                    if sub.value not in ALLOWED_NUMBERS and sub.value not in (0.25, 2.0, 4.0, 5000, 10.0):
                        bad_literals.append((sub.lineno, sub.value))
    assert not bad_literals, f"Unexpected numeric literals in integrity.py: {bad_literals}"
